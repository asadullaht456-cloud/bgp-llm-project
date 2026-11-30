import os
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

FIG_DIR = "../results/figures"
os.makedirs(FIG_DIR, exist_ok=True)

plt.rcParams.update({
    "font.size": 11,
    "axes.titlesize": 12,
    "axes.labelsize": 11,
    "legend.fontsize": 9.5,
    "figure.dpi": 300,
    "axes.spines.top": False,
    "axes.spines.right": False,
})

def load_data():
    df_12 = pd.read_csv("../results/pilot_log.csv")
    df_3 = pd.read_csv("../results/pilot_f3_log.csv")
    df = pd.concat([df_12, df_3], ignore_index=True)
    df["passed"] = df["final_status"] == "PASS"
    return df

def plot_validity_gap(df):
    models = ["llama3.2:3b", "qwen2.5-coder:3b"]
    faults = ["F1", "F2", "F3"]

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.4), sharey=True)
    x = np.arange(len(faults))
    width = 0.25

    colors = {
        "syntax": "#64748b",  # Slate
        "pass1": "#2563eb",   # Blue
        "pass3": "#3b8132",   # Green
    }

    for ax, model in zip(axes, models):
        sub = df[df["model"] == model]
        syn_vals, p1_vals, p3_vals = [], [], []
        for fc in faults:
            g = sub[sub["fault_class"] == fc]
            syn_vals.append(g["attempt_1_syntax_ok"].mean() * 100 if len(g) else 0)
            p1_vals.append(g["attempt_1_pass"].mean() * 100 if len(g) else 0)
            p3_vals.append(g["passed"].mean() * 100 if len(g) else 0)

        b1 = ax.bar(x - width, syn_vals, width, label="Attempt-1 Syntax OK", color=colors["syntax"])
        b2 = ax.bar(x, p1_vals, width, label="Pass@1 (Semantic)", color=colors["pass1"])
        b3 = ax.bar(x + width, p3_vals, width, label="Pass@3 (After Repair)", color=colors["pass3"])

        for bars in (b1, b2, b3):
            for bar in bars:
                h = bar.get_height()
                ax.annotate(
                    f"{h:.0f}%",
                    xy=(bar.get_x() + bar.get_width() / 2, h),
                    xytext=(0, 3),
                    textcoords="offset points",
                    ha="center", va="bottom", fontsize=8.5
                )

        ax.set_title(f"Model: {model}", fontweight="bold")
        ax.set_xticks(x)
        ax.set_xticklabels(["F1\n(ASN Mismatch)", "F2\n(Prefix Filter)", "F3\n(Route Leak)"])
        ax.set_ylim(0, 115)
        ax.grid(axis="y", linestyle="--", alpha=0.4)

    axes[0].set_ylabel("Rate (%)")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=3, frameon=False, bbox_to_anchor=(0.5, 1.02))
    fig.tight_layout(rect=[0, 0, 1, 0.93])

    for ext in ("png", "pdf"):
        out = os.path.join(FIG_DIR, f"fig1_validity_gap.{ext}")
        fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    print("Saved fig1_validity_gap.png / .pdf")

def plot_cpu_cost(df):
    models = ["llama3.2:3b", "qwen2.5-coder:3b"]
    faults = ["F1", "F2", "F3"]

    labels = []
    avg_run_t = []
    time_per_valid = []

    for fc in faults:
        for model in models:
            g = df[(df["model"] == model) & (df["fault_class"] == fc)]
            short_m = "Llama3.2" if "llama" in model else "Qwen2.5"
            labels.append(f"{fc}\n{short_m}")
            avg_run_t.append(g["total_wall_time_sec"].mean())
            n_valid = int(g["passed"].sum())
            time_per_valid.append(g["total_wall_time_sec"].sum() / n_valid if n_valid > 0 else 0)

    x = np.arange(len(labels))
    width = 0.36

    fig, ax = plt.subplots(figsize=(9.5, 4.4))
    b1 = ax.bar(x - width / 2, avg_run_t, width, label="Avg Wall Time / Run (s)", color="#64748b")
    b2 = ax.bar(x + width / 2, time_per_valid, width, label="Effective Time / Valid Scenario (s)", color="#3b8132")

    for bar in b1:
        h = bar.get_height()
        ax.annotate(f"{h:.0f}s", xy=(bar.get_x() + bar.get_width() / 2, h),
                    xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontsize=8.5)

    for bar, val in zip(b2, time_per_valid):
        if val > 0:
            ax.annotate(f"{val:.0f}s", xy=(bar.get_x() + bar.get_width() / 2, val),
                        xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontsize=8.5)
        else:
            ax.annotate("N/A\n(0 valid)", xy=(bar.get_x() + bar.get_width() / 2, 10),
                        ha="center", va="bottom", fontsize=8, color="#b91c1c", fontweight="bold")

    ax.set_ylabel("Wall-Clock Time on CPU (seconds)")
    ax.set_title("Generation Cost: Wall Time per Run vs. Effective Time per Valid Scenario", fontweight="bold")
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylim(0, max(time_per_valid) * 1.15)
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    ax.legend(frameon=False, loc="upper left")
    fig.tight_layout()

    for ext in ("png", "pdf"):
        out = os.path.join(FIG_DIR, f"fig2_cpu_cost.{ext}")
        fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    print("Saved fig2_cpu_cost.png / .pdf")

if __name__ == "__main__":
    df = load_data()
    plot_validity_gap(df)
    plot_cpu_cost(df)
    print(f"All figures exported to {FIG_DIR}")
