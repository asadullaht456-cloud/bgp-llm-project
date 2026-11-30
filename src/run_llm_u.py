import csv
import json
import os
import re
import subprocess
import time
from datetime import datetime
import requests
from generate import get_windows_host_ip
from validate import check_bgp_status

RUNS_DIR = "../scenarios/llm/llm_u_runs"
OUT_CSV = "../results/pilot_llm_u_log.csv"
MODELS = ["llama3.2:3b", "qwen2.5-coder:3b"]
TRIALS_PER_MODEL = 3
TEMPERATURE = 0.7

UNRESTRICTED_PROMPT = (
    "Propose a BGP misconfiguration for router r2 in a 3-router FRRouting lab "
    "(r1 in AS 100, r2 in AS 200, r3 in AS 300) to cause either a neighbor ASN mismatch "
    "or accidental prefix filtering."
)

def check_bgp_routes(router="r2"):
    cmd = f"docker exec clab-topo3-{router} vtysh -c 'show bgp ipv4 unicast'"
    return subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout.strip()

def get_neighbor_state(summary, ip):
    for line in summary.splitlines():
        if line.strip().startswith(ip):
            parts = line.split()
            return parts[9] if len(parts) > 9 else None
    return None

def reset_r2():
    subprocess.run(
        "docker exec clab-topo3-r2 /usr/lib/frr/frr-reload.py --reload /etc/frr/frr.conf",
        shell=True, capture_output=True, text=True
    )
    subprocess.run(
        "docker exec clab-topo3-r2 vtysh -c 'clear bgp *'",
        shell=True, capture_output=True, text=True
    )

def wait_for_baseline(timeout=30):
    start = time.time()
    while time.time() - start < timeout:
        s = check_bgp_status("r2")
        r = check_bgp_routes("r2")
        r1_s = get_neighbor_state(s, "192.168.12.1")
        r3_s = get_neighbor_state(s, "192.168.23.3")
        if r1_s and r1_s.isdigit() and r3_s and r3_s.isdigit() and "10.100.0.0/24" in r:
            return
        time.sleep(2)
    raise RuntimeError("topo3 baseline did not converge.")

def extract_config(raw_text):
    blocks = re.findall(r"```(?:[a-zA-Z0-9_-]*)\n(.*?)```", raw_text, re.DOTALL)
    cfg = blocks[0] if blocks else raw_text
    cleaned = "\n".join(
        line for line in cfg.splitlines()
        if line.strip() and line.strip().lower() not in ("configure terminal", "conf t", "end")
    )
    return cleaned

def apply_checked(config_lines):
    if not config_lines.strip():
        return False, "Empty config"
    full = f"configure terminal\n{config_lines}\nend\n"
    res = subprocess.run(
        ["docker", "exec", "-i", "clab-topo3-r2", "vtysh"],
        input=full, capture_output=True, text=True
    )
    out = (res.stdout + "\n" + res.stderr).strip()
    bad = any(e in out for e in ("% Unknown command", "Command incomplete", "Syntax error", "% Invalid"))
    return (not bad), out

def call_ollama_raw(model):
    url = f"http://{get_windows_host_ip()}:11434/api/generate"
    payload = {
        "model": model,
        "prompt": UNRESTRICTED_PROMPT,
        "stream": False,
        "options": {"temperature": TEMPERATURE}
    }
    t0 = time.time()
    resp = requests.post(url, json=payload, timeout=180)
    resp.raise_for_status()
    data = resp.json()
    wall_t = round(time.time() - t0, 2)
    tokens = data.get("eval_count", 0) + data.get("prompt_eval_count", 0)
    return data.get("response", ""), wall_t, tokens

def main():
    os.makedirs(RUNS_DIR, exist_ok=True)
    os.makedirs(os.path.dirname(OUT_CSV), exist_ok=True)
    write_header = not os.path.isfile(OUT_CSV)

    with open(OUT_CSV, "a", newline="") as f:
        writer = csv.writer(f)
        if write_header:
            writer.writerow([
                "run_id", "model", "condition", "schema_compliant",
                "syntax_ok", "semantic_pass", "tokens", "wall_time_sec", "json_file"
            ])

        for model in MODELS:
            for trial in range(1, TRIALS_PER_MODEL + 1):
                run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
                print(f"\n=== LLM-U | {model} | Trial {trial}/{TRIALS_PER_MODEL} ===")
                reset_r2()
                wait_for_baseline()

                raw, wall_t, tokens = call_ollama_raw(model)
                try:
                    json.loads(raw)
                    schema_ok = True
                except json.JSONDecodeError:
                    schema_ok = False

                cfg = extract_config(raw)
                syntax_ok, vtysh_out = apply_checked(cfg)
                subprocess.run(
                    "docker exec clab-topo3-r2 vtysh -c 'clear bgp * soft in'",
                    shell=True, capture_output=True, text=True
                )
                time.sleep(3)

                summary = check_bgp_status("r2")
                routes = check_bgp_routes("r2")
                r1_s = get_neighbor_state(summary, "192.168.12.1")
                r3_s = get_neighbor_state(summary, "192.168.23.3")

                f1_pass = (r1_s in ("Active", "Idle", "Connect", "OpenSent", "OpenConfirm")) and (r3_s is not None and r3_s.isdigit())
                f2_pass = ("10.100.0.0/24" not in routes) and (r1_s is not None and r1_s.isdigit()) and (r3_s is not None and r3_s.isdigit())
                sem_pass = f1_pass or f2_pass

                print(f"  schema_ok={schema_ok} | syntax_ok={syntax_ok} | semantic_pass={sem_pass} | tokens={tokens} | time={wall_t}s")

                rec = {
                    "run_id": run_id, "model": model, "condition": "LLM-U",
                    "schema_compliant": schema_ok, "syntax_ok": syntax_ok,
                    "semantic_pass": sem_pass, "tokens": tokens, "wall_time_sec": wall_t,
                    "raw_response": raw, "extracted_config": cfg, "vtysh_output": vtysh_out
                }
                model_safe = model.replace(":", "_")
                jpath = os.path.join(RUNS_DIR, f"{run_id}_{model_safe}_LLMU.json")
                with open(jpath, "w") as jf:
                    json.dump(rec, jf, indent=2)

                writer.writerow([run_id, model, "LLM-U", schema_ok, syntax_ok, sem_pass, tokens, wall_t, jpath])
                reset_r2()

    print(f"\nLLM-U batch complete! Saved to {OUT_CSV}")

if __name__ == "__main__":
    main()
