import csv
import json
import os
import subprocess
import time
from datetime import datetime
import requests
from generate import get_windows_host_ip, generate_scenario
from validate import apply_fault, check_bgp_status

RUNS_DIR = "../scenarios/llm/runs"
LOG_CSV = "../results/experiment_log.csv"

def get_neighbor_state(bgp_output, neighbor_ip):
    for line in bgp_output.splitlines():
        if line.strip().startswith(neighbor_ip):
            parts = line.split()
            return parts[9] if len(parts) > 9 else None
    return None

def is_established(bgp_output, neighbor_ip):
    state = get_neighbor_state(bgp_output, neighbor_ip)
    return state is not None and state.isdigit()

def is_session_down(bgp_output, neighbor_ip):
    state = get_neighbor_state(bgp_output, neighbor_ip)
    return state in ("Active", "Idle", "Connect", "OpenSent", "OpenConfirm")

def reset_router(router):
    reload_cmd = f"docker exec clab-topo3-{router} /usr/lib/frr/frr-reload.py --reload /etc/frr/frr.conf"
    subprocess.run(reload_cmd, shell=True, capture_output=True, text=True)
    subprocess.run(f"docker exec clab-topo3-{router} vtysh -c 'clear bgp *'", shell=True, capture_output=True, text=True)

def wait_for_baseline(router, expected_peers, timeout=30):
    print(f"Waiting for baseline peers {expected_peers} on {router} to be Established...")
    start = time.time()
    while time.time() - start < timeout:
        bgp_output = check_bgp_status(router)
        if all(is_established(bgp_output, ip) for ip in expected_peers):
            print("-> Baseline verified: all peers Established.")
            return bgp_output
        time.sleep(2)
    raise RuntimeError(f"Baseline peers did not reach Established within {timeout}s.\n{bgp_output}")

def request_repair(previous_scenario, bgp_output, target_neighbor_ip, model="qwen2.5-coder:3b"):
    url = f"http://{get_windows_host_ip()}:11434/api/generate"

    prompt = f"""You are a network routing expert. Your previous FRRouting BGP F1 fault configuration failed semantic validation.

Previous JSON output (FAILED):
{json.dumps(previous_scenario, indent=2)}

Clean baseline 'show bgp summary' output from the router:
{bgp_output}

Why it failed:
- Neighbor {target_neighbor_ip} is still UP (Established) with its correct remote-as.
- You either modified a non-existent IP or kept {target_neighbor_ip}'s valid remote-as unchanged.

How to fix it:
1. Target ONLY neighbor {target_neighbor_ip}. Do NOT reference 192.168.1.1 or any other IP.
2. Under the local router bgp process, change neighbor {target_neighbor_ip}'s remote-as to a WRONG ASN (e.g., 999) so an F1 ASN mismatch breaks the session.

Respond ONLY with a corrected valid JSON object using the exact same schema:
{{
  "fault_class": "F1",
  "router": "{previous_scenario.get('router', 'r2')}",
  "config_change": "<bounded FRR config lines>",
  "claimed_effect": "<one sentence>",
  "expected_observations": {{
    "command": "show bgp summary",
    "expected": "session down"
  }}
}}"""

    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "format": "json"
    }

    response = requests.post(url, json=payload, timeout=120)
    response.raise_for_status()
    return json.loads(response.json().get("response", "{}"))

def save_run_artifacts(run_record):
    """Saves the full JSON log of all attempts and appends a summary row to experiment_log.csv."""
    os.makedirs(RUNS_DIR, exist_ok=True)
    os.makedirs(os.path.dirname(LOG_CSV), exist_ok=True)

    run_id = run_record["run_id"]
    fault_class = run_record["fault_class"]
    status = run_record["final_status"]
    model_safe = run_record["model"].replace(":", "_")

    json_path = os.path.join(RUNS_DIR, f"{run_id}_{fault_class}_{model_safe}_{status}.json")
    with open(json_path, "w") as f:
        json.dump(run_record, f, indent=2)

    file_exists = os.path.isfile(LOG_CSV)
    with open(LOG_CSV, "a", newline="") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow([
                "run_id", "model", "fault_class", "target_neighbor_ip",
                "attempt_1_pass", "final_status", "attempts_used",
                "total_wall_time_sec", "json_file"
            ])
        writer.writerow([
            run_id,
            run_record["model"],
            fault_class,
            run_record["target_neighbor_ip"],
            run_record["attempt_1_pass"],
            status,
            run_record["attempts_used"],
            run_record["total_wall_time_sec"],
            json_path
        ])

    print(f"-> Full run log saved to: {json_path}")
    print(f"-> Summary row appended to: {LOG_CSV}")

def run_bounded_pipeline(target_neighbor_ip="192.168.12.1", unaffected_peer="192.168.23.3", model="qwen2.5-coder:3b", max_repairs=2):
    baseline_peers = [target_neighbor_ip, unaffected_peer]
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_start = time.time()

    run_record = {
        "run_id": run_id,
        "model": model,
        "fault_class": "F1",
        "target_neighbor_ip": target_neighbor_ip,
        "unaffected_peer": unaffected_peer,
        "attempt_1_pass": False,
        "final_status": "FAIL",
        "attempts_used": 0,
        "total_wall_time_sec": 0.0,
        "attempts": []
    }

    print("0. Ensuring clean baseline before starting...")
    reset_router("r2")
    wait_for_baseline("r2", baseline_peers)

    print("\n1. Generating initial scenario...")
    t0 = time.time()
    scenario = generate_scenario(model=model)
    gen_time = round(time.time() - t0, 2)

    if "error" in scenario:
        print("Generation failed:", scenario)
        run_record["attempts"].append({"attempt_number": 1, "error": scenario, "wall_time_sec": gen_time})
        run_record["total_wall_time_sec"] = round(time.time() - run_start, 2)
        save_run_artifacts(run_record)
        return

    for attempt in range(max_repairs + 1):
        router = scenario.get("router", "r2")
        config_change = scenario.get("config_change", "")

        print(f"\n--- Attempt {attempt + 1} on {router} ---")
        print(config_change)

        apply_fault(router, config_change)
        time.sleep(3)

        bgp_output = check_bgp_status(router)
        print("\nObserved BGP Truth:\n" + bgp_output)

        target_down = is_session_down(bgp_output, target_neighbor_ip)
        other_up = is_established(bgp_output, unaffected_peer)
        passed = target_down and other_up

        run_record["attempts"].append({
            "attempt_number": attempt + 1,
            "router": router,
            "llm_wall_time_sec": gen_time,
            "llm_json": scenario,
            "target_down": target_down,
            "unaffected_peer_up": other_up,
            "passed": passed,
            "bgp_output": bgp_output
        })
        run_record["attempts_used"] = attempt + 1

        if passed:
            print(f"\n[PASS] Semantic validation succeeded on attempt {attempt + 1}!")
            if attempt == 0:
                run_record["attempt_1_pass"] = True
            run_record["final_status"] = "PASS"
            reset_router(router)
            break

        print(f"\n[FAIL] Validation failed (target_down={target_down}, unaffected_peer_up={other_up}).")
        print(f"Resetting {router} back to clean baseline...")
        reset_router(router)
        clean_bgp_output = wait_for_baseline(router, baseline_peers)

        if attempt < max_repairs:
            print("Requesting repair from Ollama using verified clean baseline...")
            t0 = time.time()
            scenario = request_repair(scenario, clean_bgp_output, target_neighbor_ip, model=model)
            gen_time = round(time.time() - t0, 2)
        else:
            print("Max repair attempts reached. Logging semantic failure.")

    run_record["total_wall_time_sec"] = round(time.time() - run_start, 2)
    save_run_artifacts(run_record)

if __name__ == "__main__":
    run_bounded_pipeline(target_neighbor_ip="192.168.12.1", unaffected_peer="192.168.23.3", model="qwen2.5-coder:3b", max_repairs=2)
