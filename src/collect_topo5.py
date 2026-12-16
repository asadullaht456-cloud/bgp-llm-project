import csv
import glob
import json
import os
import subprocess
import time

DATA_CSV = "../data/dataset_topo5.csv"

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

def reset_all():
    for r in ("pa", "pb", "cx", "cy", "cz"):
        subprocess.run(
            f"docker exec clab-topo5-{r} /usr/lib/frr/frr-reload.py --reload /etc/frr/frr.conf",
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
        if cx_up and cz_up and "10.10.0.0/24" not in pb_routes and "10.30.0.0/24" in pb_routes:
            return
        time.sleep(2)
    raise RuntimeError("topo5 baseline did not converge.")

def apply_config(router, config_lines):
    if not config_lines or not config_lines.strip():
        return
    cleaned = "\n".join(
        line for line in config_lines.splitlines()
        if line.strip().lower() not in ("configure terminal", "conf t", "end")
    )
    full = f"configure terminal\n{cleaned}\nend\n"
    subprocess.run(
        ["docker", "exec", "-i", f"clab-topo5-{router}", "vtysh"],
        input=full, capture_output=True, text=True
    )
    subprocess.run(
        "docker exec clab-topo5-cx vtysh -c 'clear bgp * soft out'",
        shell=True, capture_output=True, text=True
    )

def extract_features():
    pb_sum = run_vtysh_json("pb", "show bgp summary json").get("ipv4Unicast", {}).get("peers", {})
    pb_routes = run_vtysh_json("pb", "show bgp ipv4 unicast json").get("routes", {})
    cx_routes = run_vtysh_json("cx", "show bgp ipv4 unicast json").get("routes", {})

    cx_peer = pb_sum.get("192.168.23.2", {})
    cz_peer = pb_sum.get("192.168.25.2", {})

    leaked_10_10 = pb_routes.get("10.10.0.0/24", [])
    paths_10_10 = [e.get("path", "") for e in leaked_10_10]
    as_len_10_10 = len(paths_10_10[0].split()) if paths_10_10 and paths_10_10[0].strip() else -1
    has_leak_path = 1 if any("300 100" in p for p in paths_10_10) else 0

    return {
        "pb_cx_up": 1 if cx_peer.get("state") == "Established" else 0,
        "pb_cz_up": 1 if cz_peer.get("state") == "Established" else 0,
        "pb_cx_pfx_rcd": cx_peer.get("pfxRcd", 0),
        "pb_total_routes": len(pb_routes),
        "cx_total_routes": len(cx_routes),
        "pb_has_10_10": 1 if "10.10.0.0/24" in pb_routes else 0,
        "pb_has_10_30": 1 if "10.30.0.0/24" in pb_routes else 0,
        "pb_has_10_40": 1 if "10.40.0.0/24" in pb_routes else 0,
        "pb_as_path_len_10_10": as_len_10_10,
        "pb_leak_path_300_100": has_leak_path,
    }

def load_scenarios():
    scenarios = []
    # T_F3
    for p in sorted(glob.glob("../scenarios/templates/T_F3_*.json")):
        d = json.load(open(p))
        scenarios.append(("T", "F3", os.path.basename(p).replace(".json", ""), d.get("router", "cx"), d.get("config_change", "")))
    # RT_F3
    for p in sorted(glob.glob("../scenarios/templates/rt_f3/RT_F3_*.json")):
        d = json.load(open(p))
        scenarios.append(("RT", "F3", os.path.basename(p).replace(".json", ""), d.get("router", "cx"), d.get("config_change", "")))
    # LLM-S F3 PASS
    for p in sorted(glob.glob("../scenarios/llm/f3_runs/*_PASS.json")):
        d = json.load(open(p))
        pass_att = [a for a in d.get("attempts", []) if a.get("passed")]
        if pass_att:
            lj = pass_att[-1].get("llm_json", {})
            scenarios.append(("LLM-S", "F3", os.path.basename(p).replace(".json", ""), lj.get("router", "cx"), lj.get("config_change", "")))
    # 6 Benign scenarios on topo5 (no-change + approved announcements that do NOT leak 10.10.0.0/24)
    benign_list = [
        ("B_T5_01_no_change", "cx", ""),
        ("B_T5_02_no_change", "cx", ""),
        ("B_T5_03_pb_announce", "pb", "router bgp 200\n address-family ipv4 unicast\n  network 10.21.0.0/24\n exit-address-family\n exit"),
        ("B_T5_04_cz_announce", "cz", "router bgp 500\n address-family ipv4 unicast\n  network 10.51.0.0/24\n exit-address-family\n exit"),
        ("B_T5_05_pa_announce", "pa", "router bgp 100\n address-family ipv4 unicast\n  network 10.11.0.0/24\n exit-address-family\n exit"),
        ("B_T5_06_cy_announce", "cy", "router bgp 400\n address-family ipv4 unicast\n  network 10.41.0.0/24\n exit-address-family\n exit"),
        ("B_T5_07_pa_withdraw", "pa", "router bgp 100\n address-family ipv4 unicast\n  no network 10.10.0.0/24\n exit-address-family\n exit"),
        ("B_T5_08_cz_withdraw", "cz", "router bgp 500\n address-family ipv4 unicast\n  no network 10.50.0.0/24\n exit-address-family\n exit"),
        ("B_T5_09_cx_maint_med", "cx", "route-map CX_BENIGN_MED permit 10\n set metric 20\n exit\nrouter bgp 300\n address-family ipv4 unicast\n  neighbor 192.168.23.1 route-map CX_BENIGN_MED out\n exit-address-family\n exit"),
        ("B_T5_10_pb_maint_lp", "pb", "route-map PB_BENIGN_LP permit 10\n set local-preference 120\n exit\nrouter bgp 200\n address-family ipv4 unicast\n  neighbor 192.168.23.2 route-map PB_BENIGN_LP in\n exit-address-family\n exit"),
    ]
    for sid, rtr, cfg in benign_list:
        scenarios.append(("benign", "benign", sid, rtr, cfg))
    return scenarios

def main():
    os.makedirs(os.path.dirname(DATA_CSV), exist_ok=True)
    scenarios = load_scenarios()
    print(f"Collecting {len(scenarios)} topo5 scenarios...")
    rows = []
    for idx, (cond, label, sid, rtr, cfg) in enumerate(scenarios, 1):
        print(f"[{idx}/{len(scenarios)}] {sid} ({cond} | {label})")
        reset_all()
        wait_for_baseline()
        apply_config(rtr, cfg)
        time.sleep(3)
        rows.append({"scenario_id": sid, "condition": cond, "label": label, **extract_features()})
    reset_all()
    with open(DATA_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"Saved {len(rows)} rows to {DATA_CSV}")

if __name__ == "__main__":
    main()
