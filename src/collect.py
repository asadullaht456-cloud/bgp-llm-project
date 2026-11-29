import csv
import glob
import json
import os
import subprocess
import time

DATA_CSV = "../data/dataset.csv"

def run_vtysh_json(router, command):
    """Runs a FRR 'show ... json' command and returns parsed Python dict."""
    cmd = ["docker", "exec", f"clab-topo3-{router}", "vtysh", "-c", command]
    res = subprocess.run(cmd, capture_output=True, text=True)
    out = res.stdout
    idx = out.find("{")
    if idx == -1:
        return {}
    try:
        return json.loads(out[idx:])
    except json.JSONDecodeError:
        return {}

def reset_all_routers():
    """Reloads clean baseline frr.conf on r1, r2, and r3."""
    for r in ("r1", "r2", "r3"):
        subprocess.run(
            f"docker exec clab-topo3-{r} /usr/lib/frr/frr-reload.py --reload /etc/frr/frr.conf",
            shell=True, capture_output=True, text=True
        )
    subprocess.run(
        "docker exec clab-topo3-r2 vtysh -c 'clear bgp *'",
        shell=True, capture_output=True, text=True
    )

def wait_for_baseline(timeout=30):
    """Blocks until r2 has both peers Established and sees all 3 baseline prefixes."""
    start = time.time()
    while time.time() - start < timeout:
        summary = run_vtysh_json("r2", "show bgp summary json")
        peers = summary.get("ipv4Unicast", {}).get("peers", {})
        r1_up = peers.get("192.168.12.1", {}).get("state") == "Established"
        r3_up = peers.get("192.168.23.3", {}).get("state") == "Established"

        routes = run_vtysh_json("r2", "show bgp ipv4 unicast json").get("routes", {})
        if r1_up and r3_up and "10.100.0.0/24" in routes and "10.30.0.0/24" in routes:
            return
        time.sleep(2)
    raise RuntimeError("Baseline did not converge within 30s.")

def apply_config(router, config_lines, fault_class):
    if not config_lines or not config_lines.strip():
        return
    cleaned = "\n".join(
        line for line in config_lines.splitlines()
        if line.strip().lower() not in ("configure terminal", "conf t", "end")
    )
    full_config = f"configure terminal\n{cleaned}\nend\n"
    subprocess.run(
        ["docker", "exec", "-i", f"clab-topo3-{router}", "vtysh"],
        input=full_config, capture_output=True, text=True
    )
    if fault_class == "F2":
        subprocess.run(
            f"docker exec clab-topo3-{router} vtysh -c 'clear bgp * soft in'",
            shell=True, capture_output=True, text=True
        )

def extract_features():
    """Extracts per-session, per-prefix, and per-router BGP features across r1, r2, and r3."""
    summary = run_vtysh_json("r2", "show bgp summary json").get("ipv4Unicast", {})
    peers = summary.get("peers", {})
    routes = run_vtysh_json("r2", "show bgp ipv4 unicast json").get("routes", {})
    routes_r1 = run_vtysh_json("r1", "show bgp ipv4 unicast json").get("routes", {})
    routes_r3 = run_vtysh_json("r3", "show bgp ipv4 unicast json").get("routes", {})

    r1 = peers.get("192.168.12.1", {})
    r3 = peers.get("192.168.23.3", {})

    r1_up = 1 if r1.get("state") == "Established" else 0
    r3_up = 1 if r3.get("state") == "Established" else 0

    def as_path_len(prefix):
        if prefix not in routes or not routes[prefix]:
            return -1
        path_str = routes[prefix][0].get("path", "").strip()
        return len(path_str.split()) if path_str else 0

    return {
        "r1_session_up": r1_up,
        "r3_session_up": r3_up,
        "established_count": r1_up + r3_up,
        "total_peers": len(peers),
        "r1_pfx_rcd": r1.get("pfxRcd", 0),
        "r3_pfx_rcd": r3.get("pfxRcd", 0),
        "r1_uptime_ms": r1.get("peerUptimeMsec", 0),
        "r3_uptime_ms": r3.get("peerUptimeMsec", 0),
        "total_routes_r1": len(routes_r1),
        "total_routes_r2": len(routes),
        "total_routes_r3": len(routes_r3),
        "has_10_100": 1 if "10.100.0.0/24" in routes else 0,
        "has_10_200": 1 if "10.200.0.0/24" in routes else 0,
        "has_10_30": 1 if "10.30.0.0/24" in routes else 0,
        "as_path_len_10_100": as_path_len("10.100.0.0/24"),
        "as_path_len_10_30": as_path_len("10.30.0.0/24"),
    }

def load_all_scenarios():
    """Collects T, RT, Benign, and verified PASS LLM-S scenarios."""
    scenarios = []

    patterns = [
        ("T", "../scenarios/templates/T_*.json"),
        ("RT", "../scenarios/templates/rt/RT_*.json"),
        ("benign", "../scenarios/benign/B*.json"),
    ]
    for cond, pattern in patterns:
        for path in sorted(glob.glob(pattern)):
            d = json.load(open(path))
            scenarios.append({
                "scenario_id": os.path.basename(path).replace(".json", ""),
                "condition": cond,
                "fault_class": d.get("fault_class", cond),
                "router": d.get("router", "r2"),
                "config_change": d.get("config_change", ""),
            })

    for path in sorted(glob.glob("../scenarios/llm/pilot_runs/*_PASS.json")):
        d = json.load(open(path))
        passing_attempts = [a for a in d.get("attempts", []) if a.get("passed")]
        if not passing_attempts:
            continue
        llm_json = passing_attempts[-1].get("llm_json", {})
        scenarios.append({
            "scenario_id": os.path.basename(path).replace(".json", ""),
            "condition": "LLM-S",
            "fault_class": d.get("fault_class", "unknown"),
            "router": llm_json.get("router", "r2"),
            "config_change": llm_json.get("config_change", ""),
        })

    return scenarios

def main():
    os.makedirs(os.path.dirname(DATA_CSV), exist_ok=True)
    scenarios = load_all_scenarios()
    print(f"Found {len(scenarios)} verified scenarios to collect features from.")

    rows = []
    for idx, sc in enumerate(scenarios, 1):
        print(f"[{idx}/{len(scenarios)}] Replaying {sc['scenario_id']} ({sc['condition']} | {sc['fault_class']})...")
        reset_all_routers()
        wait_for_baseline()

        apply_config(sc["router"], sc["config_change"], sc["fault_class"])
        time.sleep(3)

        feats = extract_features()
        row = {
            "scenario_id": sc["scenario_id"],
            "condition": sc["condition"],
            "label": sc["fault_class"],
            **feats
        }
        rows.append(row)

    reset_all_routers()

    if rows:
        with open(DATA_CSV, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        print(f"\nSaved {len(rows)} feature rows to {DATA_CSV}")

if __name__ == "__main__":
    main()
