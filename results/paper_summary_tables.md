# Experimental Results Summary (RQ1–RQ5)

## Table 1: Validity & Repair Effectiveness (RQ1 / RQ2)

| Model | Fault | Runs | Syntax OK (Att 1) | Pass@1 | Pass@3 (Final) | Avg Attempts |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| llama3.2:3b | F1 | 7 | 100.0% | 100.0% | 100.0% | 1.00 |
| llama3.2:3b | F2 | 7 | 28.6% | 28.6% | 42.9% | 2.29 |
| llama3.2:3b | F3 | 5 | 40.0% | 0.0% | 0.0% | 3.00 |
| qwen2.5-coder:3b | F1 | 7 | 85.7% | 85.7% | 85.7% | 1.29 |
| qwen2.5-coder:3b | F2 | 7 | 0.0% | 0.0% | 0.0% | 3.00 |
| qwen2.5-coder:3b | F3 | 5 | 40.0% | 20.0% | 20.0% | 2.60 |

## Table 2: Generation Cost on CPU-Only Ollama (RQ5)

| Model | Fault | Total Tokens | Avg Tokens/Run | Avg Wall Time (s) | Valid Scenarios | Time per Valid Scenario (s) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| llama3.2:3b | F1 | 4231 | 604 | 47.0 | 7 | 47.0 |
| llama3.2:3b | F2 | 15299 | 2186 | 188.4 | 3 | 439.7 |
| llama3.2:3b | F3 | 14221 | 2844 | 188.9 | 0 | N/A (0 valid) |
| qwen2.5-coder:3b | F1 | 6424 | 918 | 47.9 | 6 | 55.9 |
| qwen2.5-coder:3b | F2 | 23157 | 3308 | 230.4 | 0 | N/A (0 valid) |
| qwen2.5-coder:3b | F3 | 13795 | 2759 | 144.7 | 1 | 723.3 |

## Table 3: Configuration Diversity (RQ3)

| Condition | Total Scenarios | Unique Config Shapes | Uniqueness Ratio |
| :--- | :---: | :---: | :---: |
| T | 3 | 3 | 100.0% |
| RT | 25 | 25 | 100.0% |
| LLM-S (PASS) | 21 | 14 | 66.7% |