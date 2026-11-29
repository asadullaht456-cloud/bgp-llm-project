import glob
import json
import os
import pandas as pd

OUT_MD = "../results/paper_summary_tables.md"

def normalize_cfg(cfg):
    if not isinstance(cfg, str):
        return ""
    lines = [l.strip() for l in cfg.splitlines() if l.strip()]
    return " ; ".join(lines)

def main():
    df_12 = pd.read_csv("../results/pilot_log.csv")
    df_3 = pd.read_csv("../results/pilot_f3_log.csv")
    df = pd.concat([df_12, df_3], ignore_index=True)

    # Deduplicate if pilot_log.csv had earlier 2-trial runs mixed in: keep all rows
    df["passed"] = df["final_status"] == "PASS"

    lines = ["# Experimental Results Summary (RQ1–RQ5)\n"]

    # 1. RQ1 / RQ2: Validity by Model and Fault Class
    lines.append("## Table 1: Validity & Repair Effectiveness (RQ1 / RQ2)\n")
    lines.append("| Model | Fault | Runs | Syntax OK (Att 1) | Pass@1 | Pass@3 (Final) | Avg Attempts |")
    lines.append("| :--- | :--- | :---: | :---: | :---: | :---: | :---: |")
    for (model, fc), grp in df.groupby(["model", "fault_class"]):
        n = len(grp)
        syn = grp["attempt_1_syntax_ok"].mean() * 100
        p1 = grp["attempt_1_pass"].mean() * 100
        p3 = grp["passed"].mean() * 100
        att = grp["attempts_used"].mean()
        lines.append(f"| {model} | {fc} | {n} | {syn:.1f}% | {p1:.1f}% | {p3:.1f}% | {att:.2f} |")
    lines.append("")

    # 2. RQ5: Cost Analysis (Tokens & Wall Time)
    lines.append("## Table 2: Generation Cost on CPU-Only Ollama (RQ5)\n")
    lines.append("| Model | Fault | Total Tokens | Avg Tokens/Run | Avg Wall Time (s) | Valid Scenarios | Time per Valid Scenario (s) |")
    lines.append("| :--- | :--- | :---: | :---: | :---: | :---: | :---: |")
    for (model, fc), grp in df.groupby(["model", "fault_class"]):
        tot_tok = int(grp["total_tokens"].sum())
        avg_tok = grp["total_tokens"].mean()
        avg_t = grp["total_wall_time_sec"].mean()
        n_valid = int(grp["passed"].sum())
        t_per_valid = f"{grp['total_wall_time_sec'].sum() / n_valid:.1f}" if n_valid > 0 else "N/A (0 valid)"
        lines.append(f"| {model} | {fc} | {tot_tok} | {avg_tok:.0f} | {avg_t:.1f} | {n_valid} | {t_per_valid} |")
    lines.append("")

    # 3. RQ3: Config Diversity (T vs RT vs Validated LLM-S)
    cond_shapes = {"T": set(), "RT": set(), "LLM-S (PASS)": set()}
    cond_counts = {"T": 0, "RT": 0, "LLM-S (PASS)": 0}

    for p in glob.glob("../scenarios/templates/T_*.json"):
        cond_counts["T"] += 1
        cond_shapes["T"].add(normalize_cfg(json.load(open(p)).get("config_change", "")))

    for p in glob.glob("../scenarios/templates/rt/RT_*.json") + glob.glob("../scenarios/templates/rt_f3/RT_*.json"):
        cond_counts["RT"] += 1
        cond_shapes["RT"].add(normalize_cfg(json.load(open(p)).get("config_change", "")))

    for p in glob.glob("../scenarios/llm/pilot_runs/*_PASS.json") + glob.glob("../scenarios/llm/f3_runs/*_PASS.json"):
        d = json.load(open(p))
        pass_att = [a for a in d.get("attempts", []) if a.get("passed")]
        if pass_att:
            cond_counts["LLM-S (PASS)"] += 1
            cond_shapes["LLM-S (PASS)"].add(normalize_cfg(pass_att[-1].get("llm_json", {}).get("config_change", "")))

    lines.append("## Table 3: Configuration Diversity (RQ3)\n")
    lines.append("| Condition | Total Scenarios | Unique Config Shapes | Uniqueness Ratio |")
    lines.append("| :--- | :---: | :---: | :---: |")
    for cond in ["T", "RT", "LLM-S (PASS)"]:
        tot = cond_counts[cond]
        uniq = len(cond_shapes[cond])
        ratio = f"{(uniq / tot * 100):.1f}%" if tot > 0 else "N/A"
        lines.append(f"| {cond} | {tot} | {uniq} | {ratio} |")

    output = "\n".join(lines)
    with open(OUT_MD, "w") as f:
        f.write(output)

    print(output)
    print(f"\nSaved paper summary tables to {OUT_MD}")

if __name__ == "__main__":
    main()
