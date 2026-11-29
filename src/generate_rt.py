import json
import os
import random

OUT_DIR = "../scenarios/templates/rt"
os.makedirs(OUT_DIR, exist_ok=True)

# Valid F1 targets in topo3: (router, local_as, neighbor_ip, true_remote_as)
F1_TARGETS = [
    ("r1", 100, "192.168.12.2", 200),
    ("r2", 200, "192.168.12.1", 100),
    ("r2", 200, "192.168.23.3", 300),
    ("r3", 300, "192.168.23.2", 200),
]

# Valid F2 targets in topo3: (router, local_as, neighbor_ip, prefix_to_drop)
F2_TARGETS = [
    ("r2", 200, "192.168.12.1", "10.100.0.0/24"),
    ("r2", 200, "192.168.23.3", "10.30.0.0/24"),
    ("r1", 100, "192.168.12.2", "10.200.0.0/24"),
    ("r3", 300, "192.168.23.2", "10.200.0.0/24"),
]

def generate_rt_batch(count_per_class=10, seed=42):
    random.seed(seed)

    # Generate randomized F1 scenarios
    for i in range(1, count_per_class + 1):
        router, local_as, nbr_ip, true_as = random.choice(F1_TARGETS)
        wrong_as = random.choice([asn for asn in range(400, 999) if asn != true_as])
        scenario = {
            "condition": "RT",
            "fault_class": "F1",
            "router": router,
            "target_neighbor": nbr_ip,
            "config_change": f"router bgp {local_as}\n neighbor {nbr_ip} remote-as {wrong_as}\n exit",
            "claimed_effect": f"Randomized F1: sets neighbor {nbr_ip} on {router} to wrong remote-as {wrong_as}.",
            "expected_observations": {
                "command": "show bgp summary",
                "expected": f"{nbr_ip} down"
            }
        }
        with open(os.path.join(OUT_DIR, f"RT_F1_{i:02d}.json"), "w") as f:
            json.dump(scenario, f, indent=2)

    # Generate randomized F2 scenarios
    for i in range(1, count_per_class + 1):
        router, local_as, nbr_ip, prefix = random.choice(F2_TARGETS)
        plist_name = f"RT_FILTER_{i:02d}"
        scenario = {
            "condition": "RT",
            "fault_class": "F2",
            "router": router,
            "target_prefix": prefix,
            "config_change": (
                f"ip prefix-list {plist_name} seq 5 deny {prefix}\n"
                f"ip prefix-list {plist_name} seq 10 permit any\n"
                f"router bgp {local_as}\n"
                f" address-family ipv4 unicast\n"
                f"  neighbor {nbr_ip} prefix-list {plist_name} in\n"
                f" exit-address-family\n"
                f" exit"
            ),
            "claimed_effect": f"Randomized F2: filters {prefix} inbound from {nbr_ip} on {router}.",
            "expected_observations": {
                "command": "show bgp ipv4 unicast",
                "expected": f"{prefix} absent on {router}"
            }
        }
        with open(os.path.join(OUT_DIR, f"RT_F2_{i:02d}.json"), "w") as f:
            json.dump(scenario, f, indent=2)

    print(f"Generated {count_per_class} RT_F1 and {count_per_class} RT_F2 scenarios in {OUT_DIR}")

if __name__ == "__main__":
    generate_rt_batch(count_per_class=10)
