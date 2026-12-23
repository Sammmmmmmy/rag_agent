# P0 rerank 新基线尝试（未通过，未验收）

- 状态：**自动基线未通过（原零容忍口径）；MVP 条件验收通过，附带 U07 豁免**
- 评测集：`data/eval/rag_eval_set.yaml` v1.0.0（未修改）
- 应用代码 commit：`a8a3446`（P0 raw rerank）
- 报告字段：`mrr_at_5`（单独修正后的报告口径）
- 运行次数：2
- 自动基线结论：`baseline_passed = false`
- 人工复核：**未执行**（按本次要求）
- MVP 验收记录：[MVP-ACCEPTANCE.md](MVP-ACCEPTANCE.md)

## 硬门禁

| 指标 | Run 1 | Run 2 |
| --- | --- | --- |
| 引用结构 | 0/27 ✅ | 0/27 ✅ |
| claim 引用覆盖 | 0/39 ✅ | 0/39 ✅ |
| 无依据项 | 0/12 ✅ | 0/12 ✅ |
| Hallucinated answer | 0/10 ✅ | 0/10 ✅ |
| 不足文档零展示 | **1/5 ❌** | **1/5 ❌** |
| run_error | 0 | 0 |

失败的硬门禁是 U07：问题“青禾云管家会员是否包含延保服务？”，期望拒答，实际回答“会员权益包括…，未提及包含延保服务[1]”，引用了会员权益的 distractor chunk。旧基线此项为 0/5。

## 软目标

P0 的检索排序目标达到；但拒答和答案质量有回归：

- Hit@5 20/20 ✅，nDCG@5 0.994 ✅，MRR@5 1.000 ✅
- key_point_coverage 0.958，full_point_correct 18/20（Q04 与 Q08 未满）
- refusal_accuracy 9/10（U07），false_refusal 0

## 结论

- P0 raw rerank 在离线 direct A/B 和 30 题软目标上成功：Q01/Q15 的 Hit@5 恢复，Q04 直接检索改善。
- 但 P0 把 U07 的 distractor 证据排到更靠前，最终回答模型用“未提及”作答而不是拒答，触发零容忍硬门禁。
- 本次没有修改提示词、阈值、eval set、gold label 或旧基线。零容忍口径下该自动基线仍为未通过；产品方已按 MVP 条件验收接受 U07 1/5 为已知限制，详见 [MVP-ACCEPTANCE.md](MVP-ACCEPTANCE.md)。旧基线 `20261223T093245Z` 仍是历史零容忍通过版本。
- 相关报告：[report.md](report.md)、[report.json](report.json)。原始输出：`data/runtime/eval/20261223T102133Z/`。
