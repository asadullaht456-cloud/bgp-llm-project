# Placeholder Verification Summary (`bgp-llm-project`)

All measurements were collected inside the isolated local WSL2 lab (no external peers, no public IPs) without modifying existing data, scenarios, results, or configs.

## 1. Versions
- **Docker image (`frrouting/frr:latest`):**
  - Tag: `frrouting/frr:latest`
  - Image ID: `sha256:d19bacb84eae88b58cb0f5a6fcd3d648e5a16fa149c219100153f1f73dc52a5e`
  - RepoDigest: `frrouting/frr@sha256:990e83490108b686fd6df3b1cafa6bdbb2714acb00eedb9a89693946f46f45ce`
- **FRR `vtysh -c "show version"` (inside `clab-topo3-r2`):** `FRRouting 8.4_git (r2) on Linux(6.18.58.1-microsoft-standard-WSL2)`
- **Containerlab:** `0.81.1` (commit `1e15948d5`, date `2026-10-15T08:17:35Z`)
- **Ollama models (`ollama.exe list`):**
  - `llama3.2:3b` (`a80c4f17acd5`, 2.0 GB)
  - `qwen2.5-coder:3b` (`f72c60cabf62`, 1.9 GB)
- **Evidence:** `results/placeholder_check/offline_checks.txt`, `results/placeholder_check/offline_checks_part2.txt`, `results/placeholder_check/live_lab_checks.txt`

## 2. Wait-Time Sensitivity (F3)
Replayed the saved final `config_change` of all 9 semantically failed F3 `LLM-S` runs (`scenarios/llm/f3_runs/*F3_FAIL.json`) on `topo5` using `run_f3_pilot.py` (`reset_cx`, `wait_for_baseline`, `apply_fault_checked`, `validate_f3`) with post-mutation waits of 3 s, 10 s, and 30 s:

| Run ID | Model | 3 s | 10 s | 30 s |
| :--- | :--- | :---: | :---: | :---: |
| `20261129_181401` | `qwen2.5-coder:3b` | FAIL | FAIL | FAIL |
| `20261129_181628` | `qwen2.5-coder:3b` | FAIL | FAIL | FAIL |
| `20261129_181837` | `qwen2.5-coder:3b` | FAIL | FAIL | FAIL |
| `20261129_182238` | `qwen2.5-coder:3b` | FAIL | FAIL | FAIL |
| `20261129_182514` | `llama3.2:3b` | FAIL | FAIL | FAIL |
| `20261129_182943` | `llama3.2:3b` | FAIL | FAIL | FAIL |
| `20261129_183236` | `llama3.2:3b` | FAIL | FAIL | FAIL |
| `20261129_183545` | `llama3.2:3b` | FAIL | FAIL | FAIL |
| `20261129_183747` | `llama3.2:3b` | FAIL | FAIL | FAIL |

- **Flips to PASS at 10 s:** `0/9`
- **Flips to PASS at 30 s:** `0/9`
- **Evidence:** `results/placeholder_check/live_lab_checks.txt`

## 3. Template Oracle Pass Rates
All 3 static templates (`T`) and 25 randomized templates (`RT`) were evaluated against the `run_pilot.py` (`topo3`) and `run_f3_pilot.py` (`topo5`) oracles (all 28/28 passed `vtysh` syntax checks):
- **T (`topo3` & `topo5`):** `T F1`: **1/1 PASS**, `T F2`: **1/1 PASS**, `T F3`: **1/1 PASS** (Total `T`: **3/3 = 100.0%**)
- **RT (`topo3` & `topo5`):** `RT F1`: **9/10 PASS**, `RT F2`: **1/10 PASS**, `RT F3`: **5/5 PASS** (Total `RT`: **15/25 = 60.0%**)
- **Observed cause of `RT` oracle mismatches on `topo3`:** `RT_F1_02` caused `r3` (not `r1`) to go down (`r1_down=False, r3_up=False`); 9/10 `RT_F2` templates targeted `r1`, `r3`, or a prefix other than `10.100.0.0/24` on `r2`, whereas `run_pilot.validate_fault` checks fixed `r2`-specific conditions (`r1` down; `10.100.0.0/24` absent on `r2`).
- **Evidence:** `results/placeholder_check/live_lab_checks.txt`, `results/placeholder_check/topo3_templates_live.txt`

## 4. Warm-Up Runs (4 Validated F1 Runs)
The 4 extra F1 PASS files in `scenarios/llm/pilot_runs/` (`20261129_122452`, `20261129_122542`, `20261129_123202`, `20261129_123313`) come from an immediately preceding `v2` batch logged in `results/pilot_log_v2_orphan_f2.csv` (same date `2026-11-29`, same two models `qwen2.5-coder:3b` and `llama3.2:3b`, same temperature `0.7`, same `src/run_pilot.py` harness committed in `06be1863`).
- **Evidence:** `results/pilot_log_v2_orphan_f2.csv`, `results/placeholder_check/offline_checks.txt`, `results/placeholder_check/offline_checks_part3.txt`

## 5. Diversity (`analyze.normalize_cfg`)
- **All 21 validated `LLM-S` runs:** `14/21` (`66.7%`)
  - `llama3.2:3b`: `10/12` (`83.3%`)
  - `qwen2.5-coder:3b`: `6/9` (`66.7%`)
- **17 validated pilot runs only (`results/pilot_log.csv` + `results/pilot_f3_log.csv`):** `11/17` (`64.7%`)
  - `llama3.2:3b`: `8/10` (`80.0%`)
  - `qwen2.5-coder:3b`: `5/7` (`71.4%`)
- **Evidence:** `src/analyze.py`, `results/placeholder_check/offline_checks_part2.txt`, `results/placeholder_check/offline_checks_part3.txt`

## 6. Time/Valid Accounting
- `src/analyze.py` (line 46) computes `Time/Valid (s)` as `grp['total_wall_time_sec'].sum() / n_valid`.
- In `src/run_pilot.py` (lines 208, 281) and `src/run_f3_pilot.py` (lines 195, 265), `total_wall_time_sec = round(time.time() - run_start, 2)` wraps the **entire end-to-end trial** (baseline convergence polling, LLM inference/repair calls, `vtysh` execution, 3 s waits, and router resets)—not LLM inference time alone.
- **Evidence:** `src/analyze.py`, `src/run_pilot.py`, `src/run_f3_pilot.py`, `results/placeholder_check/offline_checks.txt`

## 7. Confusion Matrices & Rule-Based Baselines (`random_state=42`, `n_estimators=100`, 70/30 Stratified)
- **`topo3` (`['F1', 'F2', 'benign']`):**
  - Rule-based baseline ($n=54$): `[[28, 0, 0], [0, 14, 0], [0, 0, 12]]` (macro-F1 = `1.00`)
  - RF 70/30 split ($n=17$): `[[9, 0, 0], [0, 4, 0], [0, 0, 4]]` (macro-F1 = `1.00`)
  - RF cross-condition (`T+RT+benign -> LLM-S`, $n=20$): `[[17, 0, 0], [0, 3, 0], [0, 0, 0]]` (fault recall = `20/20 = 1.00`)
- **`topo5` (`['F3', 'benign']`):**
  - Rule-based baseline ($n=13$): `[[7, 0], [0, 6]]` (macro-F1 = `1.00`)
  - RF 70/30 split, all 10 features ($n=4$): `[[2, 0], [0, 2]]` (macro-F1 = `1.00`)
  - RF cross-condition, all 10 features ($n=1$): `[[1, 0], [0, 0]]` (`1/1`)
  - RF 70/30 split, ablated without `pb_leak_path_300_100` ($n=4$): `[[1, 1], [0, 2]]` (accuracy = `0.75`, macro-F1 = `0.73`: F3 F1 = `0.67`, benign F1 = `0.80`)
  - RF cross-condition, ablated ($n=1$): `[[1, 0], [0, 0]]` (`1/1`)
- **Evidence:** `results/detector_report.txt`, `src/train.py`, `src/train_topo5.py`, `results/placeholder_check/offline_checks.txt`

## 8. Benign Scenarios (18 Total)
- **`topo3` (12 scenarios in `scenarios/benign/` and `data/dataset.csv`):** 5 no-change baselines (`B2`, `B09`–`B12`) + 7 approved prefix announcements (`B1`, `B03`–`B08`).
- **`topo5` (6 scenarios in `src/collect_topo5.py` and `data/dataset_topo5.csv`):** 2 no-change baselines (`B_T5_01`–`B_T5_02`) + 4 approved prefix announcements (`B_T5_03`–`B_T5_06` on `pb`, `cz`, `pa`, `cy`) that do not leak `10.10.0.0/24`.
- **Evidence:** `scenarios/benign/*.json`, `src/collect.py`, `src/collect_topo5.py`, `results/placeholder_check/offline_checks.txt`

## 9. Cross-Check Records
- **Result:** `NOT FOUND` (no written log, doc, or git commit records manual inter-author label cross-checking).
- **Evidence:** `results/placeholder_check/offline_checks.txt`
