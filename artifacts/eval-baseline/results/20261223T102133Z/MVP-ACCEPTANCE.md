# MVP 验收记录：P0 raw-rerank 基线

- 验收日期：2026-12-23（Asia/Shanghai）
- 验收对象：[20261223T102133Z](README.md)
- 验收类型：**MVP 条件验收（硬门禁豁免）**
- 产品方选择：MVP 豁免 P0（本会话用户确认）
- 人工复核：按本次要求**未执行**
- 自动基线原始结论：`baseline_passed = false`（零容忍标准，保留不变）

## 验收结论

**P0 raw-rerank 基线按 MVP 要求验收通过，附带 U07 已知限制。**

这不是原零容忍硬门禁下的通过。原始 `report.json` / `report.md` 中的 `baseline_passed=false` 和 `不足文档零展示 1/5` 保持不变，不修改历史报告和门禁定义。

## 验收依据

- 其他硬门禁两轮全部通过：引用结构、claim 引用覆盖、无依据项、Hallucinated answer、run_error。
- 软目标达到：Hit@5 20/20、nDCG@5 0.994、MRR@5 1.000；evidence recall 1.000、all-required 20/20。
- 唯一未满足的零容忍项：`insufficient_docs_displayed` 1/5（U07）。
- 离线 Q01/Q15/Q04 低分复测：P0 修复了检索排序；Q01/Q15 恢复 Hit@5，Q04 直接检索改善。

## 豁免范围

- 仅豁免 `insufficient_docs_displayed` 的 U07 一次展示；不豁免其他硬门禁。
- U07 已知行为：回答“会员权益包括……，未提及包含延保服务”并引用会员权益片段；按严格产品规则应拒答，MVP 阶段接受为已知限制。
- 该豁免不代表 U07 答案在其他版本或后续基线中自动可接受。
- 不修改阈值、eval set、gold label 或旧基线结果；0/5 仍是后续版本目标。

## 后续条件

- P0 代码/配置：commit `a8a3446`；MRR 字段修正 commit `aa14636`。
- 若后续重新构建或修改提示词，应重跑并重新评估 U07。
- 建议在下一版本增加拒答守卫并重跑 2-run 基线，解决 U07 后再恢复零容忍门禁。
- 旧零容忍基线 `20261223T093245Z` 仍是历史通过版本；MVP 验收以 P0 带豁免为准。
