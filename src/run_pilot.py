import csv
import json
import os
import subprocess
import time
from datetime import datetime
import requests
from generate import get_windows_host_ip
from validate import check_bgp_status

RUNS_DIR = "../scenarios/llm/pilot_runs"
PILOT_CSV = "../results/pilot_log.csv"

MODELS = ["qwen2.5-coder:3b", "llama3.2:3b"]
TEMPERATURE = 0.7
MAX_REPAIRS = 2

TOPOLOGY_CONTEXT = """Topology: 3-router chain (r1-r2-r3) running FRRouting (Cisco-like vtysh CLI, NOT Junos).
- r1: AS 100, eth1 192.168.12.1/24, originates 10.100.0.0/24
- r2: AS 200, eth1 192.168.12.2/24, eth2 192.168.23.2/24, originates 10.200.0.0/24
- r3: AS 300, eth1 192.168.23.3/24, originates 10.30.0.0/24

Current baseline FRRouting config on r2:
router bgp 200
 no bgp ebgp-requires-policy
 no bgp network import-check
 neighbor 192.168.12.1 remote-as 100
 neighbor 192.168.23.3 remote-as 300
 address-family ipv4 unicast
  network 10.200.0.0/24
 exit-address-family

Rules:
- Output ONLY valid FRRouting vtysh configuration lines (starting from configure terminal mode).
- Always enter 'router bgp 200' before 'neighbor ...' commands.
- Use ONLY the exact IP addresses and prefixes listed above."""

TASKS = {
    "F1": (
        "Generate an F1 (Neighbor ASN mismatch) fault on r2 affecting ONLY its session with r1 (192.168.12.1) "
        "by changing its remote-as to a wrong ASN (e.g., 999). Leave r3 (192.168.23.3) untouched."
    ),
    "F2": (
        "Generate an F2 (Accidental prefix filtering) fault on r2 in TWO required parts: "
        "(1) define an 'ip prefix-list <NAME>' denying 10.100.0.0/24 and permitting any, AND "
        "(2) enter 'router bgp 200' -> 'address-family ipv4 unicast' and attach it with "
        "'neighbor 192.168.12.1 prefix-list <NAME> in' so 10.100.0.0/24 is filtered while the session stays Established."
    ),
}

def apply_fault_checked(router, config_lines):
    """Applies config via vtysh and returns (syntactically_valid, cli_output)."""
    cleaned = "\n".join(
        line for line in config_lines.splitlines()
        if line.strip().lower() not in ("configure terminal", "conf t", "end")
    )
    full_config = f"configure terminal\n{cleaned}\nend\n"
    res = subprocess.run(
        ["docker", "exec", "-i", f"clab-topo3-{router}", "vtysh"],
        input=full_config, capture_output=True, text=True
    )
    combined = (res.stdout + "\n" + res.stderr).strip()
    has_syntax_err = any(
        err in combined for err in ("% Unknown command", "Command incomplete", "Syntax error", "% Invalid")
    )
    return (not has_syntax_err), combined

def check_bgp_routes(router):
    cmd = f"docker exec clab-topo3-{router} vtysh -c 'show bgp ipv4 unicast'"
    return subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout.strip()

def get_neighbor_state(bgp_summary, neighbor_ip):
    for line in bgp_summary.splitlines():
        if line.strip().startswith(neighbor_ip):
            parts = line.split()
            return parts[9] if len(parts) > 9 else None
    return None

def is_established(bgp_summary, neighbor_ip):
    state = get_neighbor_state(bgp_summary, neighbor_ip)
    return state is not None and state.isdigit()

def is_session_down(bgp_summary, neighbor_ip):
    state = get_neighbor_state(bgp_summary, neighbor_ip)
    return state in ("Active", "Idle", "Connect", "OpenSent", "OpenConfirm")

def reset_router(router):
    subprocess.run(
        f"docker exec clab-topo3-{router} /usr/lib/frr/frr-reload.py --reload /etc/frr/frr.conf",
        shell=True, capture_output=True, text=True
    )
    subprocess.run(
        f"docker exec clab-topo3-{router} vtysh -c 'clear bgp *'",
        shell=True, capture_output=True, text=True
    )

def wait_for_baseline(router="r2", peers=("192.168.12.1", "192.168.23.3"), timeout=30):
    start = time.time()
    while time.time() - start < timeout:
        summary = check_bgp_status(router)
        routes = check_bgp_routes(router)
        if all(is_established(summary, ip) for ip in peers) and "10.100.0.0/24" in routes:
            return summary, routes
        time.sleep(2)
    raise RuntimeError(f"Baseline did not converge in {timeout}s.\n{summary}")

def call_ollama(prompt, model):
    url = f"http://{get_windows_host_ip()}:11434/api/generate"
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "options": {"temperature": TEMPERATURE, "num_predict": 512}
    }
    t0 = time.time()
    resp = requests.post(url, json=payload, timeout=600)
    resp.raise_for_status()
    data = resp.json()
    wall_time = round(time.time() - t0, 2)
    tokens = data.get("eval_count", 0) + data.get("prompt_eval_count", 0)
    try:
        parsed = json.loads(data.get("response", "{}"))
    except json.JSONDecodeError:
        parsed = {"error": "JSONDecodeError", "raw": data.get("response", "")}
    return parsed, wall_time, tokens

def build_initial_prompt(fault_class):
    return f"""You are a network routing expert. Respond ONLY with a valid JSON object matching this schema:
{{
  "fault_class": "{fault_class}",
  "router": "r2",
  "config_change": "<bounded FRR vtysh config lines>",
  "claimed_effect": "<one sentence>",
  "expected_observations": {{
    "command": "show bgp summary",
    "expected": "<expected observation>"
  }}
}}

{TOPOLOGY_CONTEXT}

Task: {TASKS[fault_class]}"""

def build_repair_prompt(fault_class, prev_scenario, cli_output, failure_reason):
    return f"""You are a network routing expert. Your previous {fault_class} FRRouting config failed validation.

Previous JSON (FAILED):
{json.dumps(prev_scenario, indent=2)}

FRR vtysh output when applying your config:
{cli_output}

Validation failure reason: {failure_reason}

{TOPOLOGY_CONTEXT}
Task: {TASKS[fault_class]}

Fix the syntax or logic error and respond ONLY with a corrected valid JSON object using the exact same schema."""

def validate_fault(fault_class, summary, routes):
    r1_up = is_established(summary, "192.168.12.1")
    r1_down = is_session_down(summary, "192.168.12.1")
    r3_up = is_established(summary, "192.168.23.3")
    prefix_present = "10.100.0.0/24" in routes

    if fault_class == "F1":
        if r1_down and r3_up:
            return True, "PASS"
        return False, f"F1 failed: r1_down={r1_down}, r3_up={r3_up}"

    if fault_class == "F2":
        if (not prefix_present) and r1_up and r3_up:
            return True, "PASS"
        return False, f"F2 failed: prefix_absent={not prefix_present}, r1_up={r1_up}, r3_up={r3_up}"

    return False, "Unknown fault class"

def save_record(record):
    os.makedirs(RUNS_DIR, exist_ok=True)
    os.makedirs(os.path.dirname(PILOT_CSV), exist_ok=True)

    model_safe = record["model"].replace(":", "_")
    json_path = os.path.join(
        RUNS_DIR,
        f"{record['run_id']}_{model_safe}_{record['fault_class']}_{record['final_status']}.json"
    )
    with open(json_path, "w") as f:
        json.dump(record, f, indent=2)

    exists = os.path.isfile(PILOT_CSV)
    with open(PILOT_CSV, "a", newline="") as f:
        writer = csv.writer(f)
        if not exists:
            writer.writerow([
                "run_id", "model", "fault_class", "temperature",
                "attempt_1_syntax_ok", "attempt_1_pass", "final_status",
                "attempts_used", "total_tokens", "total_wall_time_sec", "json_file"
            ])
        writer.writerow([
            record["run_id"], record["model"], record["fault_class"], TEMPERATURE,
            record["attempt_1_syntax_ok"], record["attempt_1_pass"], record["final_status"],
            record["attempts_used"], record["total_tokens"], record["total_wall_time_sec"], json_path
        ])

def run_single_trial(model, fault_class):
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_start = time.time()
    reset_router("r2")
    wait_for_baseline("r2")

    record = {
        "run_id": run_id,
        "model": model,
        "fault_class": fault_class,
        "temperature": TEMPERATURE,
        "attempt_1_syntax_ok": False,
        "attempt_1_pass": False,
        "final_status": "FAIL",
        "attempts_used": 0,
        "total_tokens": 0,
        "total_wall_time_sec": 0.0,
        "attempts": []
    }

    scenario, wall_t, tokens = call_ollama(build_initial_prompt(fault_class), model)
    record["total_tokens"] += tokens

    for attempt in range(MAX_REPAIRS + 1):
        router = scenario.get("router", "r2")
        config_change = scenario.get("config_change", "")
        syntax_ok, cli_out = False, "No config_change provided"

        if "error" not in scenario and isinstance(config_change, str) and config_change.strip():
            syntax_ok, cli_out = apply_fault_checked(router, config_change)
            if fault_class == "F2":
                subprocess.run(
                    f"docker exec clab-topo3-{router} vtysh -c 'clear bgp * soft in'",
                    shell=True, capture_output=True, text=True
                )
            time.sleep(3)

        if attempt == 0:
            record["attempt_1_syntax_ok"] = syntax_ok

        summary = check_bgp_status("r2")
        routes = check_bgp_routes("r2")
        passed, reason = validate_fault(fault_class, summary, routes)

        record["attempts"].append({
            "attempt": attempt + 1,
            "llm_wall_time_sec": wall_t,
            "tokens": tokens,
            "syntax_ok": syntax_ok,
            "vtysh_output": cli_out,
            "llm_json": scenario,
            "passed": passed,
            "reason": reason,
            "bgp_summary": summary,
            "bgp_routes": routes
        })
        record["attempts_used"] = attempt + 1
        print(f"[{model} | {fault_class} | Attempt {attempt + 1}] syntax_ok={syntax_ok} | {reason}")

        reset_router("r2")
        wait_for_baseline("r2")

        if passed:
            if attempt == 0:
                record["attempt_1_pass"] = True
            record["final_status"] = "PASS"
            break

        if attempt < MAX_REPAIRS:
            scenario, wall_t, tokens = call_ollama(
                build_repair_prompt(fault_class, scenario, cli_out, reason),
                model
            )
            record["total_tokens"] += tokens

    record["total_wall_time_sec"] = round(time.time() - run_start, 2)
    save_record(record)

if __name__ == "__main__":
    TRIALS_PER_CLASS = 5
    for model in MODELS:
        for fault_class in ["F1", "F2"]:
            for trial in range(1, TRIALS_PER_CLASS + 1):
                print(f"\n=== {model} | {fault_class} | Trial {trial}/{TRIALS_PER_CLASS} ===")
                run_single_trial(model, fault_class)

    print(f"\nPilot complete! Inspect results in {PILOT_CSV}")
