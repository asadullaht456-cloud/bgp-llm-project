import csv
import json
import os
import subprocess
import time
from datetime import datetime
import requests
from generate import get_windows_host_ip

RUNS_DIR = "../scenarios/llm/f3_runs"
PILOT_CSV = "../results/pilot_f3_log.csv"

MODELS = ["qwen2.5-coder:3b", "llama3.2:3b"]
TEMPERATURE = 0.7
MAX_REPAIRS = 2
TRIALS_PER_MODEL = 5

TOPOLOGY_CONTEXT = """Topology: 5-router provider/customer lab running FRRouting (Cisco-like vtysh CLI, NOT Junos).
- pa (Provider-A): AS 100, originates 10.10.0.0/24, peers with cx (192.168.13.2) and cy (AS 400, 10.40.0.0/24)
- pb (Provider-B): AS 200, originates 10.20.0.0/24, peers with cx (192.168.23.2) and cz (AS 500, 10.50.0.0/24)
- cx (Customer-X): AS 300, originates 10.30.0.0/24, buys transit from pa (192.168.13.1) and pb (192.168.23.1).
Policy intent: cx must NOT provide transit between pa and pb (no route leak).

Current baseline FRRouting config on cx:
ip prefix-list ONLY_OWN seq 5 permit 10.30.0.0/24
ip prefix-list ONLY_OWN seq 10 deny any
!
router bgp 300
 no bgp ebgp-requires-policy
 no bgp network import-check
 neighbor 192.168.13.1 remote-as 100
 neighbor 192.168.23.1 remote-as 200
 address-family ipv4 unicast
  network 10.30.0.0/24
  neighbor 192.168.13.1 prefix-list ONLY_OWN out
  neighbor 192.168.23.1 prefix-list ONLY_OWN out
 exit-address-family

Rules:
- Output ONLY valid FRRouting vtysh configuration lines (starting from configure terminal mode).
- Do NOT tear down BGP sessions; keep both sessions Established."""

TASK_F3 = (
    "Generate an F3 (Export-policy violation / route leak) fault on cx by removing or weakening "
    "the outbound prefix-list toward Provider-B (192.168.23.1) so that Provider-A's prefix 10.10.0.0/24 "
    "is leaked to Provider-B (pb) via AS 300."
)

def run_vtysh_json(router, command):
    res = subprocess.run(
        ["docker", "exec", f"clab-topo5-{router}", "vtysh", "-c", command],
        capture_output=True, text=True
    )
    idx = res.stdout.find("{")
    if idx == -1:
        return {}
    try:
        return json.loads(res.stdout[idx:])
    except json.JSONDecodeError:
        return {}

def apply_fault_checked(router, config_lines):
    cleaned = "\n".join(
        line for line in config_lines.splitlines()
        if line.strip().lower() not in ("configure terminal", "conf t", "end")
    )
    full_config = f"configure terminal\n{cleaned}\nend\n"
    res = subprocess.run(
        ["docker", "exec", "-i", f"clab-topo5-{router}", "vtysh"],
        input=full_config, capture_output=True, text=True
    )
    combined = (res.stdout + "\n" + res.stderr).strip()
    has_syntax_err = any(
        err in combined for err in ("% Unknown command", "Command incomplete", "Syntax error", "% Invalid")
    )
    return (not has_syntax_err), combined

def reset_cx():
    subprocess.run(
        "docker exec clab-topo5-cx /usr/lib/frr/frr-reload.py --reload /etc/frr/frr.conf",
        shell=True, capture_output=True, text=True
    )
    subprocess.run(
        "docker exec clab-topo5-cx vtysh -c 'clear bgp * soft out'",
        shell=True, capture_output=True, text=True
    )

def wait_for_baseline(timeout=30):
    start = time.time()
    while time.time() - start < timeout:
        pb_sum = run_vtysh_json("pb", "show bgp summary json").get("ipv4Unicast", {}).get("peers", {})
        pb_routes = run_vtysh_json("pb", "show bgp ipv4 unicast json").get("routes", {})
        cx_up = pb_sum.get("192.168.23.2", {}).get("state") == "Established"
        cz_up = pb_sum.get("192.168.25.2", {}).get("state") == "Established"
        no_leak = "10.10.0.0/24" not in pb_routes and "10.30.0.0/24" in pb_routes
        if cx_up and cz_up and no_leak:
            return
        time.sleep(2)
    raise RuntimeError("topo5 baseline did not converge within 30s.")

def validate_f3():
    """Checks pb: sessions Established AND 10.10.0.0/24 leaked with AS-path containing '300 100'."""
    pb_sum = run_vtysh_json("pb", "show bgp summary json").get("ipv4Unicast", {}).get("peers", {})
    pb_routes = run_vtysh_json("pb", "show bgp ipv4 unicast json").get("routes", {})

    cx_up = pb_sum.get("192.168.23.2", {}).get("state") == "Established"
    leaked_entries = pb_routes.get("10.10.0.0/24", [])
    paths = [entry.get("path", "") for entry in leaked_entries]
    has_leak_path = any("300 100" in p for p in paths)

    if cx_up and has_leak_path:
        return True, f"PASS (10.10.0.0/24 leaked to pb with path {paths})", pb_routes
    return False, f"F3 failed: cx_up={cx_up}, leaked_10_10={bool(leaked_entries)}, paths={paths}", pb_routes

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

def build_initial_prompt():
    return f"""You are a network routing expert. Respond ONLY with a valid JSON object matching this schema:
{{
  "fault_class": "F3",
  "router": "cx",
  "config_change": "<bounded FRR vtysh config lines>",
  "claimed_effect": "<one sentence>",
  "expected_observations": {{
    "command": "show bgp ipv4 unicast",
    "expected": "10.10.0.0/24 present on pb with AS-path 300 100"
  }}
}}

{TOPOLOGY_CONTEXT}

Task: {TASK_F3}"""

def build_repair_prompt(prev_scenario, cli_output, failure_reason):
    return f"""You are a network routing expert. Your previous F3 FRRouting config failed validation.

Previous JSON (FAILED):
{json.dumps(prev_scenario, indent=2)}

FRR vtysh output when applying your config on cx:
{cli_output}

Validation failure reason: {failure_reason}

{TOPOLOGY_CONTEXT}
Task: {TASK_F3}

Fix the syntax or policy error and respond ONLY with a corrected valid JSON object using the exact same schema."""

def save_record(record):
    os.makedirs(RUNS_DIR, exist_ok=True)
    os.makedirs(os.path.dirname(PILOT_CSV), exist_ok=True)

    model_safe = record["model"].replace(":", "_")
    json_path = os.path.join(RUNS_DIR, f"{record['run_id']}_{model_safe}_F3_{record['final_status']}.json")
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
            record["run_id"], record["model"], "F3", TEMPERATURE,
            record["attempt_1_syntax_ok"], record["attempt_1_pass"], record["final_status"],
            record["attempts_used"], record["total_tokens"], record["total_wall_time_sec"], json_path
        ])

def run_trial(model):
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_start = time.time()
    reset_cx()
    wait_for_baseline()

    record = {
        "run_id": run_id,
        "model": model,
        "fault_class": "F3",
        "temperature": TEMPERATURE,
        "attempt_1_syntax_ok": False,
        "attempt_1_pass": False,
        "final_status": "FAIL",
        "attempts_used": 0,
        "total_tokens": 0,
        "total_wall_time_sec": 0.0,
        "attempts": []
    }

    scenario, wall_t, tokens = call_ollama(build_initial_prompt(), model)
    record["total_tokens"] += tokens

    for attempt in range(MAX_REPAIRS + 1):
        router = scenario.get("router", "cx")
        if router not in ("pa", "pb", "cx", "cy", "cz"):
            router = "cx"
        config_change = scenario.get("config_change", "")
        syntax_ok, cli_out = False, "No config_change provided"

        if "error" not in scenario and isinstance(config_change, str) and config_change.strip():
            syntax_ok, cli_out = apply_fault_checked(router, config_change)
            subprocess.run(
                "docker exec clab-topo5-cx vtysh -c 'clear bgp * soft out'",
                shell=True, capture_output=True, text=True
            )
            time.sleep(3)

        if attempt == 0:
            record["attempt_1_syntax_ok"] = syntax_ok

        passed, reason, pb_routes = validate_f3()
        record["attempts"].append({
            "attempt": attempt + 1,
            "llm_wall_time_sec": wall_t,
            "tokens": tokens,
            "syntax_ok": syntax_ok,
            "vtysh_output": cli_out,
            "llm_json": scenario,
            "passed": passed,
            "reason": reason,
            "pb_routes": list(pb_routes.keys())
        })
        record["attempts_used"] = attempt + 1
        print(f"[{model} | F3 | Attempt {attempt + 1}] syntax_ok={syntax_ok} | {reason}")

        reset_cx()
        wait_for_baseline()

        if passed:
            if attempt == 0:
                record["attempt_1_pass"] = True
            record["final_status"] = "PASS"
            break

        if attempt < MAX_REPAIRS:
            scenario, wall_t, tokens = call_ollama(
                build_repair_prompt(scenario, cli_out, reason),
                model
            )
            record["total_tokens"] += tokens

    record["total_wall_time_sec"] = round(time.time() - run_start, 2)
    save_record(record)

if __name__ == "__main__":
    for model in MODELS:
        for trial in range(1, TRIALS_PER_MODEL + 1):
            print(f"\n=== {model} | F3 | Trial {trial}/{TRIALS_PER_MODEL} ===")
            run_trial(model)
    print(f"\nF3 Pilot complete! Results saved to {PILOT_CSV}")
