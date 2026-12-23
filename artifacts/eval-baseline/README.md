# 评测基线评审材料（artifacts）

> 本目录包含评审输入、已验收基线、人工复核汇总，以及一次未通过的 P0 rerank 尝试。当前已验收基线为 `20261223T093245Z`；P0 尝试 `20261223T102133Z` 因 U07 拒答硬门禁失败；产品方已按 MVP 条件验收接受该已知限制（硬门禁豁免）。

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

## P0 rerank 尝试（未通过，不作为基线）

- [`results/20261223T102133Z/`](results/20261223T102133Z/)：`return_raw_scores` + 全候选 + RRF tie-break。
- 结果：`baseline_passed=false`；硬门禁「不足文档零展示」1/5（U07），两次运行均失败。
- 软目标：Hit@5 20/20、nDCG@5 0.994、MRR@5 1.000；但 refusal accuracy 9/10。
- 人工复核未执行。原零容忍报告保持未通过；MVP 已按豁免验收，见 [MVP-ACCEPTANCE.md](results/20261223T102133Z/MVP-ACCEPTANCE.md)。旧基线 `20261223T093245Z` 仍是历史零容忍通过版本。
