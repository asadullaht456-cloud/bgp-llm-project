import os
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.model_selection import train_test_split

DATA_CSV = "../data/dataset.csv"
REPORT_PATH = "../results/detector_report.txt"

FEATURE_COLS = [
    "r1_session_up", "r3_session_up", "established_count", "total_peers",
    "r1_pfx_rcd", "r3_pfx_rcd", "r1_uptime_ms", "r3_uptime_ms",
    "total_routes_r1", "total_routes_r2", "total_routes_r3",
    "has_10_100", "has_10_200", "has_10_30",
    "as_path_len_10_100", "as_path_len_10_30"
]

def rule_baseline_predict(df):
    preds = []
    for _, row in df.iterrows():
        if row["established_count"] < 2:
            preds.append("F1")
        elif row["established_count"] == 2 and (row["total_routes_r1"] < 3 or row["total_routes_r2"] < 3 or row["total_routes_r3"] < 3):
            preds.append("F2")
        else:
            preds.append("benign")
    return preds

def format_section(title, y_true, y_pred, labels):
    lines = [
        f"=== {title} ===",
        classification_report(y_true, y_pred, labels=labels, zero_division=0),
        "Confusion Matrix (rows=true, cols=pred) " + str(labels) + ":",
        str(confusion_matrix(y_true, y_pred, labels=labels)),
        ""
    ]
    return "\n".join(lines)

def main():
    os.makedirs(os.path.dirname(REPORT_PATH), exist_ok=True)
    df = pd.read_csv(DATA_CSV)
    labels = ["F1", "F2", "benign"]
    report_blocks = []

    report_blocks.append(f"Dataset shape: {df.shape}")
    report_blocks.append("Breakdown by condition and label:")
    report_blocks.append(str(pd.crosstab(df["condition"], df["label"])))
    report_blocks.append("")

    # 1. Rule-based baseline on full dataset
    rule_preds = rule_baseline_predict(df)
    report_blocks.append(format_section("1. Rule-Based Baseline (All Scenarios)", df["label"], rule_preds, labels))

    # 2. Random Forest: 70/30 stratified split by scenario
    X = df[FEATURE_COLS]
    y = df["label"]
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.3, random_state=42, stratify=y
    )
    rf = RandomForestClassifier(n_estimators=100, random_state=42)
    rf.fit(X_train, y_train)
    y_pred = rf.predict(X_test)
    report_blocks.append(format_section("2. Random Forest (70/30 Stratified Scenario Split)", y_test, y_pred, labels))

    # 3. Cross-Condition Eval (RQ4): Train on T + RT + benign -> Test on LLM-S
    train_df = df[df["condition"].isin(["T", "RT", "benign"])]
    test_df = df[df["condition"] == "LLM-S"]
    if not test_df.empty:
        rf_cross = RandomForestClassifier(n_estimators=100, random_state=42)
        rf_cross.fit(train_df[FEATURE_COLS], train_df["label"])
        cross_pred = rf_cross.predict(test_df[FEATURE_COLS])
        report_blocks.append(format_section(
            "3. Cross-Condition Random Forest (Train: T+RT+benign -> Test: LLM-S)",
            test_df["label"], cross_pred, labels
        ))

    # Top feature importances
    importances = sorted(zip(FEATURE_COLS, rf.feature_importances_), key=lambda x: x[1], reverse=True)
    report_blocks.append("=== Top Feature Importances (Random Forest) ===")
    for feat, score in importances[:8]:
        report_blocks.append(f"  {feat:20s}: {score:.4f}")

    full_report = "\n".join(report_blocks)
    with open(REPORT_PATH, "w") as f:
        f.write(full_report)

    print(full_report)
    print(f"\nSaved detector report to {REPORT_PATH}")

if __name__ == "__main__":
    main()
