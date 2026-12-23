# 30 题 × 2 轮自动基线结果

- 状态：**自动基线已执行；人工复核已完成并通过；软目标 3 项未达阈值**
- 评测输出时间戳：`20261223T093245Z`
- 评测集：`data/eval/rag_eval_set.yaml` v1.0.0
- 运行次数：2
- 自动基线结论：`baseline_passed = true`
- 应用/评测代码 commit：`7d793df568389a07ca8ad669a712a86d2624bd08`
- 原始输出目录：`data/runtime/eval/20261223T093245Z/`

本目录是自动评测与人工复核产物；人工标签已填写，`review-summary.*` 与 `review-merged.csv` 已生成。

完整报告：[report.md](report.md)；机器可读报告：[report.json](report.json)。

## 硬门禁

两次运行均通过：

| 硬门禁 | Run 1 | Run 2 |
| --- | --- | --- |
| 引用结构有效性 | 0 无效 / 27 | 0 无效 / 27 |
| claim 引用覆盖率 | 0 无引用 / 44 | 0 无引用 / 39 |
| 无依据项 | 0/12 | 0/12 |
| Hallucinated answer | 0/10 | 0/10 |
| 不足文档零展示 | 0/5 | 0/5 |
| run_error | 0 | 0 |

## 软目标提示

以下软目标未达阈值（按方案为诊断项，不改变 `baseline_passed`）：

- `Hit@5`：18/20（阈值 >= 19/20）
- `nDCG@5`：0.659（阈值 >= 0.80）
- `MRR@5`：0.575（阈值 >= 0.85；历史自动报告字段名为 `mrr_at_10`，实际按 top-5 计算；后续代码已改为 `mrr_at_5`）

Agent 检索并集的证据召回为 1.000，All-Required-Evidence Found 为 20/20；主要差距在检索组件原始查询的排序指标。

## 人工复核

- 基础样本 17/30 + 异常题：
  - Run 1 复核表 20 行（基础 17 + 15 个异常，其中与基础重合）
  - Run 2 复核表 21 行（基础 17 + 17 个异常，其中与基础重合）
- 复核表：[review-run-1.csv](review-run-1.csv)、[review-run-2.csv](review-run-2.csv)
- 需要在表中填写 `human_label`、三个 `human_*` 门禁字段和 `human_notes`。
- 填完后运行：

  ```bash
  .venv/bin/python scripts/summarize_review.py --input-dir artifacts/eval-baseline/results/20261223T093245Z
  ```

- 复核表未填写前，人工复核结论为待完成；人工复核已完成，详见 [review-summary.md](review-summary.md)。

## 质量异常提示

- Q04 自动结果为 `partial`（要点覆盖 0.667），原因是自动 judge 把“官方零售价 2499 元”作为必需要点；人工复核判定 `pass`，因为题干只问售价是否包含安装服务，没有询问具体售价。该差异属于评测集 Q04 的 rubrics 过指定，不是产品失效；正式自动报告仍保留原始 19/20 与 0.983。
- 其他异常包括部分异常检索上限、直接检索 Hit@5 未命中、部分不可回答题触发 `agent_search_limit_reached`；详见报告和复核表的 `anomaly_reasons`。
