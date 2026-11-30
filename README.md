# LLM-Assisted Generation and Validation of Synthetic BGP Misconfiguration Scenarios

Empirical evaluation of locally hosted 3B-parameter LLMs (`llama3.2:3b`, `qwen2.5-coder:3b`) vs. static (`T`) and randomized (`RT`) templates for generating verifiable BGP misconfigurations in Containerlab + FRRouting.

**Authors:** Asad Ullah, Isha Tur Raazia (Department of Software Engineering, UET Lahore)

## Environment & Reproducibility
* **Host:** Windows 11 25H2 (WSL2), Intel Core i5-10210U, 16 GB RAM (CPU-only Ollama inference)
* **Lab Stack:** Containerlab `0.81.1`, Docker, FRRouting (`frrouting/frr:latest`, `8.4_git`, digest `sha256:990e83490108b686fd6df3b1cafa6bdbb2714acb00eedb9a89693946f46f45ce`, ID `d19bacb84eae`)
* **Local Models:** `llama3.2:3b` (ID `a80c4f17acd5`, 2.0 GB), `qwen2.5-coder:3b` (ID `f72c60cabf62`, 1.9 GB) via Ollama (`temperature=0.7`, max 2 repair attempts)

## Repository Structure
* `lab/` — Containerlab topologies (`topo3.clab.yml`, `topo5.clab.yml`) and baseline FRR configs
* `scenarios/` — Gold-standard (`T`), randomized (`RT`), benign, and archived `LLM-S` / `LLM-U` JSON logs
* `src/` — Generation, validation, repair, feature collection, detector training, and plotting scripts
* `data/` — Collected BGP control-plane feature datasets (`dataset.csv`, `dataset_topo5.csv`)
* `results/` — Pilot logs, RQ1–RQ5 summary tables, detector reports, and 300-DPI figures (`results/figures/`)
* `paper/` — IEEE LaTeX source (`main.tex`)

## Key Results Summary
* **Validity (RQ1/RQ2):** `LLM-S` Pass@3 drops from 85.7–100.0% on F1 (ASN mismatch) to 0.0–42.9% on F2 (prefix filtering) and 0.0–20.0% on F3 (route leak). Unrestricted `LLM-U` scores 0.0% (0/6) semantic validity.
* **Diversity (RQ3):** `RT` achieves 100.0% (25/25) unique config shapes vs. 66.7% (14/21) for validated `LLM-S`.
* **Detector Generalization (RQ4):** Random Forest trained on `T + RT + benign` achieves 1.00 F1 on validated `LLM-S` faults across both `topo3` (20/20) and `topo5` (1/1).

## Reproducing Analysis & Figures
```bash
cd src
python3 analyze.py
python3 plot_results.py
python3 train.py
python3 train_topo5.py