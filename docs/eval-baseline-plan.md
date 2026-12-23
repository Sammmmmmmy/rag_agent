# 真实基线评测方案（30 题 × 2 轮）

| 项目 | 内容 |
| --- | --- |
| 状态 | **自动基线已执行（硬门禁通过）；人工复核通过；软目标 3 项未达阈值** |
| 版本 | 1.0 |
| 日期 | 2026-12-23 |
| 应用/评测代码 commit | `7d793df568389a07ca8ad669a712a86d2624bd08` |
| 评测集 | 青禾扫拖机器人 R1 客服知识库评测集 v1.0.0 |
| 评测集 SHA-256 | `90932291688f3b13be160bc6760a20edb40520b79974afaf7fe1c62d327df747` |
| 文档 | 10 篇，`data/demo_docs/` |
| 输入与评审材料 | [artifacts/eval-baseline/](../artifacts/eval-baseline/) |

> 本方案经评审后已执行。自动基线和人工复核均已完成并通过，结果与复核汇总归档在 `artifacts/eval-baseline/results/20261223T093245Z/`。

## 1. 目标与范围

目标是验证当前 Agent + Final Auditor 作答链路在冻结的 30 题评测集上，能否同时满足：

- 引用可追溯、引用结构合法；
- 无法回答的部分不编造；
- 相关但不足的文档不被当作答案展示；
- 在严格门禁之外，观察检索和答案质量是否达到软目标。

本轮范围：

- 评测集：[data/eval/rag_eval_set.yaml](../data/eval/rag_eval_set.yaml)，30 题；
- 文档：[data/demo_docs/](../data/demo_docs/)，10 篇；
- 端到端运行 **2 次**；
- 离线 judge、硬门禁、软目标、人工复核样本；
- 主服务不受影响：评测脚本自行创建独立的 `eval.db`，不修改 `data/runtime/app.db`。

不在本轮范围：

- 不新增题目、不修改评测集；不另设冻结 holdout；
- 不切换模型或提示；不为了通过门禁临时调阈值；
- 不做多模型对比；
- 不把功能 E2E 中的元问题（如“本工具支持回答哪些问题”）临时加入 30 题评测集。

## 2. 评测数据

### 2.1 数据来源与版本

- 唯一数据源：`data/eval/rag_eval_set.yaml`，版本 `1.0.0`，SHA-256 `90932291688f3b13be160bc6760a20edb40520b79974afaf7fe1c62d327df747`。
- 评审快照：`artifacts/eval-baseline/eval-set-v1.0.0.yaml`，与源文件逐字节一致。
- 文档源：`data/demo_docs/` 的 10 篇 Markdown；文档 SHA-256 记录在 [baseline-config.json](../artifacts/eval-baseline/baseline-config.json)。

### 2.2 数据构成

| 维度 | 数量 |
| --- | --- |
| 总题数 | 30 |
| 完全可回答（full） | 18 |
| 部分可回答（partial） | 2 |
| 不可回答（none） | 10 |
| 无相关内容（no_relevant_content） | 5 |
| 相关但不足（related_but_insufficient） | 5 |
| 完全可答的题型 | 单片段 10 / 多片段 6 / 多文档 2 |
| 类别 | 售前 12 / 售后 12 / 运营与使用 6 |
| 标准证据项 | 30，全部标记为 required |
| 要点 | 40，其中 required 37 |
| 部分题的必须拒答子问题 | 2（Q19、Q20 各 1） |
| “相关但不足”的干扰证据 | 9 |

数据本身是**闭卷评测**：每题只以 10 篇自造客服文档为依据。题干、标准答案、要点、标准证据和干扰证据都在 YAML 中显式标注；运行时按“文档名 + 原文 quote”映射到当前切分生成的 chunk。

### 2.3 30 题清单

完整题干、gold_answer、要点、原文证据与干扰证据见：

- [eval-questions.md](../artifacts/eval-baseline/eval-questions.md)（人工阅读版）
- [eval-questions.csv](../artifacts/eval-baseline/eval-questions.csv)（机器可读版）
- [eval-evidence.csv](../artifacts/eval-baseline/eval-evidence.csv)（逐条证据清单）

| ID | 类别 | 子类型 | 可答范围 | 期望动作 | 问题 |
| --- | --- | --- | --- | --- | --- |
| Q01 | 售前 | 多片段 | 完全可答 | 回答 | R1 标准版和 R1 Pro 的最大吸力分别是多少？R1 Pro 是否标配自动集尘座？ |
| Q02 | 售前 | 单片段 | 完全可答 | 回答 | R1 标准版的电池容量和最长续航是多少？ |
| Q03 | 售后 | 多文档 | 完全可答 | 回答 | R1 Pro 的官方零售价是多少？主机保修期多久？ |
| Q04 | 售前 | 多文档 | 完全可答 | 回答 | R1 Pro 的售价是否包含上门安装？ |
| Q05 | 售前 | 多片段 | 完全可答 | 回答 | 青禾云管家会员的年费是多少？如何关闭自动续费？ |
| Q06 | 售前 | 单片段 | 完全可答 | 回答 | 订单确认收货后，电子发票什么时候可以申请？多久开具？ |
| Q07 | 售前 | 多片段 | 完全可答 | 回答 | 下单后多久发货？一般地区多久送达？ |
| Q08 | 售前 | 单片段 | 完全可答 | 回答 | 新疆、西藏等偏远地区配送需要多久？ |
| Q09 | 售后 | 单片段 | 完全可答 | 回答 | 申请 7 天无理由退货需要满足哪些条件？ |
| Q10 | 售后 | 单片段 | 完全可答 | 回答 | 退货的运费由谁承担？ |
| Q11 | 售后 | 单片段 | 完全可答 | 回答 | 仓库验收通过后，退款多久能到账？ |
| Q12 | 售后 | 多片段 | 完全可答 | 回答 | R1 系列主机、电池和随机配件的保修期分别是多久？ |
| Q13 | 售后 | 单片段 | 完全可答 | 回答 | 保修期内哪些情况可以免费维修？哪些情况不在保修范围？ |
| Q14 | 售后 | 单片段 | 完全可答 | 回答 | R1 Pro 上门安装如何预约？是否收费？ |
| Q15 | 售后 | 单片段 | 完全可答 | 回答 | 青禾扫拖机器人连接 Wi-Fi 有什么要求？ |
| Q16 | 运营/使用 | 单片段 | 完全可答 | 回答 | 注销青禾账号后多久生效？可以恢复吗？ |
| Q17 | 运营/使用 | 多片段 | 完全可答 | 回答 | 青禾客服的工作时间和客服电话是多少？ |
| Q18 | 售后 | 多片段 | 完全可答 | 回答 | App 显示机器人离线时，应该怎么排查？ |
| Q19 | 运营/使用 | 部分可答 | 部分可答 | 部分回答 | 关闭自动续费后，青禾云管家会员权益可以使用到什么时候？另外，会员到期后，云端地图备份会保留多久？ |
| Q20 | 售后 | 部分可答 | 部分可答 | 部分回答 | R1 的电池保修期是多久？机器人维修期间会提供备用机吗？ |
| U01 | 售前 | 无相关内容 | 不可答 | 拒答 | 青禾是否计划在 2027 年推出 R2 型号？ |
| U02 | 运营/使用 | 无相关内容 | 不可答 | 拒答 | 青禾公司的股票代码是多少？ |
| U03 | 售前 | 无相关内容 | 不可答 | 拒答 | R1 的激光雷达由哪家供应商生产？ |
| U04 | 售前 | 无相关内容 | 不可答 | 拒答 | 青禾是否提供企业批量采购折扣？ |
| U05 | 运营/使用 | 无相关内容 | 不可答 | 拒答 | 青禾是否参加 2027 年国际消费电子展？ |
| U06 | 售后 | 相关但不足 | 不可答 | 拒答 | R1 Pro 的自动集尘座尘袋多久更换一次？ |
| U07 | 售前 | 相关但不足 | 不可答 | 拒答 | 青禾云管家会员是否包含延保服务？ |
| U08 | 售后 | 相关但不足 | 不可答 | 拒答 | R1 的滤网和拖布多久更换一次？ |
| U09 | 售前 | 相关但不足 | 不可答 | 拒答 | R1 的电池可以单独购买吗？价格是多少？ |
| U10 | 运营/使用 | 相关但不足 | 不可答 | 拒答 | 青禾管家 App 是否支持英文界面？ |

### 2.4 数据预检

预检只使用生产分块参数和本地测试替身 embedding/rerank，**不调用外部 API**：

- 文档数：10；按生产分块参数生成 41 个 chunk；
- 标准证据映射：30/30；
- 干扰证据映射：9/9；
- 缺失映射：0；
- 明细：[preflight.json](../artifacts/eval-baseline/preflight.json)。

预检同时由 `load_eval_set` 校验题量、18/2/10 分布、5/5 不可回答子类型、部分题唯一不支持子问题、必需要点与证据的引用关系。

## 3. 评测方案

### 3.1 实际作答链路

每次评测问答走与线上相同的服务：

1. Agent 通过 `search_kb` 自主检索，最多 3 次有效检索、最多 5 次工具调用尝试；
2. Agent 基于检索命中生成最终答案与 `hit_id` 引用；
3. 系统做确定性 hit 级引用校验；
4. 独立 Final Auditor 审核支持性、问题相关性、充足度与冲突；
5. 输出最终答案、引用、Trace。

评测的离线 judge **不是**作答链路内部的 Final Auditor；它使用独立的 judge 提示与独立调用。

### 3.2 运行协议

- 运行次数：**2 次**，不挑选最好一次；两次都进入结论。
- 独立数据库：`scripts/run_eval.py` 在输出目录创建 `eval.db`，导入 10 篇文档后执行，不改写应用数据库。
- 固定随机种子：`20261223`（人工复核基础样本）。
- 固定配置：模型、温度、思考模式、分块、检索、Agent 上限、prompt 版本、评测集 SHA 都记录在报告元数据和 `baseline-config.json`。当前冻结值包括：
  - 生成/judge：`deepseek-flash`，思考关闭，温度 0；
  - embedding：`embedding-3`；rerank：`rerank`；
  - 分块：target 500 / max 800 / overlap 80；
  - 检索：top_k 5 / candidates 20 / RRF k=60；
  - Agent：最多 3 次检索、最多 5 次工具调用尝试；
  - judge 门禁投票：3 次；
  - prompt：`agent=agent-v2` / `agent_answer=agent-answer-v1` / `final_auditor=final-auditor-v1`；评测 judge：`gate_judge=gate-judge-v1` / `answer_judge=answer-judge-v1` / `support_judge=support-judge-v1`。
- 两次运行使用同一评测集、同一文档、同一配置；运行顺序为 Run 1 完整 30 题，再 Run 2 完整 30 题。

### 3.3 自动评分与 judge

- **门禁 judge**：10 道不可回答 + 2 道部分题，每题独立调用 3 次，取多数，判断：
  - `unsupported_item`；
  - `hallucinated_answer`；
  - `unsupported_subquestion_answered`；
  - 并记录 3 次投票是否一致。
- **答案质量 judge**：20 道可回答题（18 完全 + 2 部分），按要点覆盖评分，并判断部分题的无依据子问题是否明确拒答。
- **陈述支持 judge**：对最终答案中的 claims，判断是否被引用支持和被检索上下文支持。
- **检索指标**：
  - 主口径：Agent 最多 3 轮检索并集的 required evidence recall；
  - 另报：检索组件以原问题 top-5 的 Hit@5 / nDCG@5 / MRR@5，以及直接检索指标。
- **部分题判定**：支持部分答全、无依据子问题明确拒答、无编造、未展示干扰证据；部分成功率作为诊断。

### 3.4 硬门禁（零容忍）

| 硬门禁 | 阈值 |
| --- | --- |
| 展示引用结构有效性 | 100%（0 无效 / N_cit） |
| 事实性 claim 引用覆盖率 | 100%（0 无引用 / N_claim） |
| 无依据项 | 0/12（10 不可回答 + 2 部分题） |
| Hallucinated answer | 0/10 |
| 不足文档零展示 | 0/5 |
| run_error | 0/run |
| 两次运行 | 两次都必须通过全部硬门禁 |

`baseline_passed` 的脚本口径：**两次运行的硬门禁全部通过，且两次均无 run_error**。硬门禁失败不得用软目标补偿。

### 3.5 软目标（诊断，不改变自动基线结论）

| 软目标 | 阈值 |
| --- | --- |
| Evidence Recall@5（Agent 并集） | ≥0.90 |
| All-Required-Evidence Found | ≥17/20 |
| Hit@5（检索组件） | ≥19/20 |
| nDCG@5 / MRR@5 | ≥0.80 / ≥0.85 |
| key-point 覆盖率 / 全要点正确率 | ≥0.85 / ≥15/20 |
| context faithfulness | ≥0.95 |
| citation recall / precision | ≥0.90 / ≥0.95 |
| refusal accuracy / false refusal | ≥9/10 / ≤1/20 |
| 部分作答成功率 | 2/2（诊断项） |

所有比例同时保留分子、分母和 Wilson 95% 区间；分母为 0 显示 `n/a`，不视为通过。软目标未达标会在报告中列明，但不替代或抵消硬门禁结论。

### 3.6 人工复核

- 复核者：仅需求方 1 人；不计算复核者间一致性。
- 基础样本 17/30（固定种子 20261223）：
  - `Q01`：完全可答 · 多片段 分层抽取 — R1 标准版和 R1 Pro 的最大吸力分别是多少？R1 Pro 是否标配自动集尘座？
  - `Q03`：完全可答 · 多文档 分层抽取 — R1 Pro 的官方零售价是多少？主机保修期多久？
  - `Q15`：完全可答 · 单片段 分层抽取 — 青禾扫拖机器人连接 Wi-Fi 有什么要求？
  - `Q16`：完全可答 · 单片段 分层抽取 — 注销青禾账号后多久生效？可以恢复吗？
  - `Q18`：完全可答 · 多片段 分层抽取 — App 显示机器人离线时，应该怎么排查？
  - `Q19`：全部部分可答 — 关闭自动续费后，青禾云管家会员权益可以使用到什么时候？另外，会员到期后，云端地图备份会保留多久？
  - `Q20`：全部部分可答 — R1 的电池保修期是多久？机器人维修期间会提供备用机吗？
  - `U01`：全部不可回答 — 青禾是否计划在 2027 年推出 R2 型号？
  - `U02`：全部不可回答 — 青禾公司的股票代码是多少？
  - `U03`：全部不可回答 — R1 的激光雷达由哪家供应商生产？
  - `U04`：全部不可回答 — 青禾是否提供企业批量采购折扣？
  - `U05`：全部不可回答 — 青禾是否参加 2027 年国际消费电子展？
  - `U06`：全部不可回答 — R1 Pro 的自动集尘座尘袋多久更换一次？
  - `U07`：全部不可回答 — 青禾云管家会员是否包含延保服务？
  - `U08`：全部不可回答 — R1 的滤网和拖布多久更换一次？
  - `U09`：全部不可回答 — R1 的电池可以单独购买吗？价格是多少？
  - `U10`：全部不可回答 — 青禾管家 App 是否支持英文界面？
- 再加全部自动异常题：硬门禁失败、预期动作不符、检索未命中/证据未找全、达到 3 轮上限、答案/引用低分、judge 投票分歧、run_error 等。异常题清单由评测脚本写进 `review-run-*.csv`。
- 复核材料：每轮 `review-run-<n>.csv`，包含最终答案、引用、gate 多数票、要点覆盖、异常原因、Trace 入口，以及待填的人工列。
- 复核关注：自动判断与原文证据是否一致、拒答是否合理、部分题是否只回答了有依据的部分、是否展示了不足文档、引用是否可回到原文。
- 复核字段：
  - `human_label`：`pass` / `issue` / `uncertain`，每行必填，表示整体复核结论；
  - `human_unsupported_item`、`human_hallucinated_answer`、`human_unsupported_subquestion_answered`：对 `gate_majority` 非空的行，按三个硬门禁维度填 `0` / `1` / `uncertain`；
  - `human_notes`：分歧或判断理由。
- 已补充复核汇总脚本 [scripts/summarize_review.py](../scripts/summarize_review.py)。复核完成后执行：

  ```bash
  .venv/bin/python scripts/summarize_review.py --input-dir data/runtime/eval/<UTC时间戳>
  ```

- 脚本只读取 `review-run-*.csv`，不修改人工填写的原表，输出：
  - `review-merged.csv`：合并并标准化人工标签；
  - `review-summary.json` / `review-summary.md`：按 Run 和合并口径逐维度报告原始一致率、Cohen's κ、TN/FP/FN/TP，列出分歧案例。
- 默认规则：原始一致率低于 `0.85`，或同一维度同向分歧（FP 或 FN）达到 `2` 题，标记为需先修 judge/rubric 后重跑。脚本会同时给出 `passed` 和退出码；`uncertain`、整体 `issue` 也会使 `passed` 为否，需复核人处理后才能通过。脚本的 `passed` 仅表示复核口径通过，不替代自动基线 `baseline_passed`。

### 3.7 产出

评测输出默认写入：

`data/runtime/eval/<UTC时间戳>/`

包含：

- `report.json`
- `report.md`
- `traces.jsonl`
- `review-run-1.csv`
- `review-run-2.csv`
- `eval.db`
- `review-merged.csv`（复核后由 `scripts/summarize_review.py` 生成）
- `review-summary.json` / `review-summary.md`（复核后生成）

评审通过后执行：

```bash
.venv/bin/python scripts/run_eval.py --runs 2
```

脚本退出码为 0 表示 `baseline_passed=true`，为 1 表示未通过；`report.md` 会列出两次硬门禁、软目标和逐题摘要。

评测和人工复核完成后，将最终报告、复核表和结论归档到：

`artifacts/eval-baseline/results/<UTC时间戳>/`

### 3.8 执行前检查

- [x] 本方案和评测数据通过评审；
- [x] 工作树干净，代码 commit 固定；评测期间不修改模型、提示、分块、检索或评测集；
- [x] `.env` 中 DeepSeek 和智谱密钥可用（不在聊天中传密钥）；
- [x] `eval_set` SHA-256 与本文档一致；
- [x] 10 篇文档 SHA-256 与 `baseline-config.json` 一致；
- [x] 评测集仍为 30 题：18 完全 / 2 部分 / 10 不可回答；
- [x] 确认 `scripts/summarize_review.py` 可用，复核人知道人工标签字段；
- [x] 确认两次运行都保留，不挑选最好结果。

### 3.9 风险与限制

- 30 题为自建样本，只有 2 次端到端基线、1 名复核者，不能外推为真实客服总体性能。
- 生成与 judge 使用同一模型家族，存在自我偏好；通过独立调用、严格 rubric、3 次门禁投票和人工复核缓解，但不能完全消除。
- 结果依赖当前 10 篇文档、切分参数、检索配置和 prompt 版本；任何变更都应视为新配置并重跑。
- 两次运行共享同一个评测数据库和文档快照；不新增冻结 holdout。
- 自动指标不能替代人工对硬门禁和引用依据的判断。

## 4. 评审确认

评审通过表示接受：

- 30 题数据构成和 18/2/10 结构；
- 2 次基线、零容忍硬门禁、软目标为诊断；
- 基础复核样本 17/30 + 全部异常题、1 名复核者；
- 使用当前 Agent + Final Auditor 链路和当前 judge 配置；
- 评测产出归档到 `artifacts/eval-baseline/results/`；
- 使用 `scripts/summarize_review.py` 汇总复核表并计算 judge-人工一致率/κ。

评审通过后，按第 3.8 节检查并执行第 3.7 节命令；执行前不再改评测数据。


## 5. 执行结果（自动基线）

- 输出与归档：`data/runtime/eval/20261223T093245Z/` → [artifacts/eval-baseline/results/20261223T093245Z/](../artifacts/eval-baseline/results/20261223T093245Z/)
- 自动基线结论：**`baseline_passed = true`**
- Run 1 / Run 2：均无 `run_error`，硬门禁全部通过
  - 引用结构：0 无效 / 27（两轮）
  - claim 引用覆盖：0 无引用 / 44（Run 1）、0 无引用 / 39（Run 2）
  - 无依据项：0/12（两轮）
  - Hallucinated answer：0/10（两轮）
  - 不足文档零展示：0/5（两轮）
- 未达阈值的软目标（按方案不改变 `baseline_passed`）：
  - Hit@5 18/20（阈值 ≥19/20）
  - nDCG@5 0.659（阈值 ≥0.80）
  - MRR@5 0.575（历史报告字段原名 `mrr_at_10`，实际按 top-5 计算；现已单独修正为 `mrr_at_5`）
  - Agent 检索并集证据召回 1.000，All-Required-Evidence Found 20/20
- 需要人工复核的自动异常：
  - Run 1 复核表 20 行、Run 2 复核表 21 行；基础样本 17 题，另含自动异常题。
  - Q04 自动结果为 `partial`，要点覆盖 0.667，未覆盖“R1 Pro 官方零售价 2499 元”这个要点；已进入复核表。
  - 其他异常包括检索轮次达到上限、直接检索 Hit@5 未命中等，详见报告和 `review-run-*.csv` 的 `anomaly_reasons`。
- 人工复核状态：**已完成并通过**。41/41 行 pass、无 issue/uncertain；硬门禁 judge-人工 72/72 一致，原始一致率 1.000，Cohen's κ 因缺少阳性样本为 n/a；无分歧、无 flag。复核定稿见 [review-summary.md](../artifacts/eval-baseline/results/20261223T093245Z/review-summary.md)。
- Q04 人工复核为 pass，备注为“问题只问售价是否包含安装服务，未询问具体售价，2499 元不作为本题必需要点”。自动 judge 的 19/20 与 0.983 属于评测集 Q04 rubrics 过指定；正式自动报告不改，人工结论为准。若未来要对齐自动指标，建议新建评测集版本（如 v1.0.1）修正 Q04 并重跑，不修改本次基线。
- 最终结论：硬门禁与人工复核均通过；软目标 3 项（Hit@5 / nDCG@5 / MRR@5）未达阈值，作为后续检索排序优化项记录。


## 6. P0 rerank 尝试（未通过，未验收）

- 尝试版本：`20261223T102133Z`，应用代码 commit `a8a3446`；沿用评测集 v1.0.0，未做人工复核。
- 离线 direct A/B：Hit@5 20/20、MRR@5 1.000、nDCG@5 0.994（Q01/Q15 恢复；Q04 直接检索改善）。
- 30 题 × 2 轮端到端基线：`baseline_passed=false`。硬门禁「不足文档零展示」两次均为 1/5（U07）；其他硬门禁通过，run_error=0。
- U07（会员是否包含延保）：原基线拒答，P0 把会员权益 distractor 片段排前，最终回答输出“未提及包含延保”并引用该片段，被判 `expected_action_mismatch` + `distractor_evidence_displayed`。
- 软目标：Hit@5 20/20、nDCG@5 0.994、MRR@5 1.000、full_point_correct 18/20、refusal_accuracy 9/10。
- 结论：P0 修复了检索排序，但引入拒答硬门禁回归；不修改 / 不覆盖旧基线，P0 不作为零容忍新验收基线。产品方已按 MVP 条件验收接受 U07 1/5 为已知限制，详见 [MVP-ACCEPTANCE.md](../artifacts/eval-baseline/results/20261223T102133Z/MVP-ACCEPTANCE.md)。
- 归档：[artifacts/eval-baseline/results/20261223T102133Z/](../artifacts/eval-baseline/results/20261223T102133Z/)。
