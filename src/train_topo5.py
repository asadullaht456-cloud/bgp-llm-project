import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.model_selection import train_test_split

DATA_CSV = "../data/dataset_topo5.csv"
REPORT_PATH = "../results/detector_topo5_report.txt"
FEATS = [
    "pb_cx_up", "pb_cz_up", "pb_cx_pfx_rcd", "pb_total_routes", "cx_total_routes",
    "pb_has_10_10", "pb_has_10_30", "pb_has_10_40", "pb_as_path_len_10_10", "pb_leak_path_300_100"
]

df = pd.read_csv(DATA_CSV)
labels = ["F3", "benign"]
out = [f"Dataset shape: {df.shape}", str(pd.crosstab(df["condition"], df["label"])), ""]

# 1. Rule baseline
rule_pred = ["F3" if (r["pb_has_10_10"] == 1 and r["pb_leak_path_300_100"] == 1) else "benign" for _, r in df.iterrows()]
out += ["=== 1. Rule-Based Baseline (topo5 F3 vs benign) ===",
        classification_report(df["label"], rule_pred, labels=labels, zero_division=0),
        str(confusion_matrix(df["label"], rule_pred, labels=labels)), ""]

# 2. Random Forest 70/30
X_tr, X_te, y_tr, y_te = train_test_split(df[FEATS], df["label"], test_size=0.3, random_state=42, stratify=df["label"])
rf = RandomForestClassifier(n_estimators=100, random_state=42).fit(X_tr, y_tr)
out += ["=== 2. Random Forest (70/30 Stratified Split) ===",
        classification_report(y_te, rf.predict(X_te), labels=labels, zero_division=0),
        str(confusion_matrix(y_te, rf.predict(X_te), labels=labels)), ""]

# 3. Cross-Condition (Train: T+RT+benign -> Test: LLM-S)
tr = df[df["condition"].isin(["T", "RT", "benign"])]
te = df[df["condition"] == "LLM-S"]
if not te.empty:
    rf_c = RandomForestClassifier(n_estimators=100, random_state=42).fit(tr[FEATS], tr["label"])
    out += ["=== 3. Cross-Condition RF (Train: T+RT+benign -> Test: LLM-S F3) ===",
            classification_report(te["label"], rf_c.predict(te[FEATS]), labels=labels, zero_division=0),
            str(confusion_matrix(te["label"], rf_c.predict(te[FEATS]), labels=labels)), ""]

report = "\n".join(out)
with open(REPORT_PATH, "w") as f:
    f.write(report)
print(report)
