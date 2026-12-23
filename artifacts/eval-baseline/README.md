# 评测基线评审材料（artifacts）

> 本目录包含评审输入、自动基线结果和人工复核汇总；**自动基线硬门禁与人工复核均已通过**，软目标 3 项未达阈值。

评测方案（含数据构成、运行协议、硬门禁、软目标和人工复核口径）在 docs：

- [docs/eval-baseline-plan.md](../../docs/eval-baseline-plan.md)

本目录包含：

| 文件 | 用途 |
| --- | --- |
| `eval-set-v1.0.0.yaml` | 评测集逐字节快照；评审和执行都以源文件的 SHA-256 为准 |
| `eval-questions.md` | 30 题的完整人工阅读版：标准答案、要点、原文证据、干扰证据 |
| `eval-questions.csv` | 30 题机器可读版 |
| `eval-evidence.csv` | 30 条标准证据 + 9 条干扰证据的逐条清单 |
| `review-base-sample.csv` | 固定种子 20261223 抽出的基础复核 17 题 |
| `preflight.json` | 本地预检结果；无外部 API 调用 |
| `baseline-config.json` | 冻结配置：代码 commit、模型、分块、检索、prompt、门禁与软目标 |
| `manifest.json` | 本目录文件的 SHA-256 清单 |
| [scripts/summarize_review.py](../../scripts/summarize_review.py) | 复核完成后合并 review-run CSV，计算 judge-人工一致率与 Cohen's κ |

约束：

- 评测集权威源仍是 `data/eval/rag_eval_set.yaml`；本目录 `eval-set-v1.0.0.yaml` 是评审快照，SHA-256 必须一致。
- 自动基线已执行，`report.md`、`report.json`、`review-run-*.csv`、Trace、评测库以及复核后的 `review-summary.*`、`review-merged.csv` 已归档到 [`results/20261223T093245Z/`](results/20261223T093245Z/)。
- 不在本目录保存 API Key。
- 人工复核只由需求方 1 人完成；基础 17 题 + 全部异常题。runner 生成待填复核表，复核后运行 `scripts/summarize_review.py` 汇总并计算一致率/κ，口径见方案第 3.6 节。
