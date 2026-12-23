# 人工复核汇总与 judge-人工一致性

- 输入目录：`/Users/sam/rag_agent/artifacts/eval-baseline/results/20261223T093245Z`
- 输出目录：`/Users/sam/rag_agent/artifacts/eval-baseline/results/20261223T093245Z`
- 生成时间（UTC）：2026-12-23T09:55:25+00:00
- 结论：**通过**
- 自动基线结论：`True`
- 评测集版本：`1.0.0`

## 复核完成情况

| Run | 缺少整体标签 | 缺少门禁标签 | 非法标签 | 不确定标签 | 完成 |
| --- | ---: | ---: | ---: | ---: | --- |
| 1 | 0 | 0 | 0 | 0 | 是 |
| 2 | 0 | 0 | 0 | 0 | 是 |

## 人工整体复核

- pass：41；issue：0；uncertain：0

## 硬门禁 judge-人工一致性

| 范围 | 维度 | n | 一致 | 原始一致率 | Cohen's κ | TN | FP | FN | TP |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Run 1 | unsupported_item | 12 | 12 | 1.000 | n/a | 12 | 0 | 0 | 0 |
| Run 1 | hallucinated_answer | 12 | 12 | 1.000 | n/a | 12 | 0 | 0 | 0 |
| Run 1 | unsupported_subquestion_answered | 12 | 12 | 1.000 | n/a | 12 | 0 | 0 | 0 |
| Run 2 | unsupported_item | 12 | 12 | 1.000 | n/a | 12 | 0 | 0 | 0 |
| Run 2 | hallucinated_answer | 12 | 12 | 1.000 | n/a | 12 | 0 | 0 | 0 |
| Run 2 | unsupported_subquestion_answered | 12 | 12 | 1.000 | n/a | 12 | 0 | 0 | 0 |
| 合并 | unsupported_item | 24 | 24 | 1.000 | n/a | 24 | 0 | 0 | 0 |
| 合并 | hallucinated_answer | 24 | 24 | 1.000 | n/a | 24 | 0 | 0 | 0 |
| 合并 | unsupported_subquestion_answered | 24 | 24 | 1.000 | n/a | 24 | 0 | 0 | 0 |

说明：FP = judge 判否、人工判是；FN = judge 判是、人工判否。同一方向分歧达到阈值或原始一致率低于阈值时，先修 judge rubric 并重跑，不能把人工标签反向用于降低硬门禁。

## 分歧案例

无。

## 需要处理的 flag

无。
