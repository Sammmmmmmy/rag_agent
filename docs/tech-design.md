# 技术方案（v0.2）：客服团队内部知识库问答工具

| 项目 | 内容 |
| --- | --- |
| 版本 | v0.2 |
| 日期 | 2026-12-23 |
| 状态 | 初稿，待评审 |
| 依据 | [需求分析文档 v1.1](requirements.md)、[技术调研结论](tech-research.md)、[RAG 架构调研](research/rag-architecture.md)、[RAG 评测调研](research/rag-evaluation.md)、[评测阈值与人工复核调研](research/rag-eval-thresholds.md) |
| 范围 | 需求基线、系统架构、答案链路、知识库检索、数据与接口、Web 界面、本地运行、评测与实现计划 |

## 1. 目标与设计原则

已确认的技术方向是：**有界 Agentic RAG + 混合检索**。本稿进一步落实需求 v1.1 对最终答案的要求：

> 基于检索到的知识内容，利用大模型校验可信度，最后综合可信的知识输出；没有可信内容时回答“不知道”。

设计原则：

1. **证据先行**：最终答案只允许使用本次会话中检索到的知识片段，不得使用模型自身知识补充。
2. **“可信”不是外部事实核验**：知识库是本工具的唯一权威来源。这里的“可信”指“来自当前知识库、与问题相关、能够支撑答案，并且引用可核对”，不是让模型用自己的世界知识判断知识库内容在现实中是否真实。
3. **确定性校验优先于模型判断**：`chunk_id` 白名单、原文子串和位置校验由系统规则完成，模型不能覆盖这些失败结果。
4. **校验后才能综合输出**：只有通过证据校验和陈述校验的内容才能进入最终答案；校验后不再进行无约束的自由生成。
5. **宁缺毋滥**：模型对证据或陈述不确定时按“不通过”处理；没有通过校验的内容时，以“不知道”为核心拒答。
6. **全链路可审计**：检索、校验、合成、过滤和拒答的每一步都进入 Trace；未通过校验的候选内容只存在于 Trace，不进入用户可见回答。
7. **一次最终回答**：检索 Agent 不直接向用户作答，系统在一次问答结束时只返回一次最终答案。

## 2. 系统组件与角色

```mermaid
flowchart TD
  U[用户问题] --> A[检索 Agent<br/>DeepSeek + search_kb<br/>最多 3 次检索调用]
  A --> E[候选证据集 E<br/>数据来自当前知识库]
  E --> EV[证据可信度校验器（大模型）<br/>筛选可信证据集 T]
  EV -->|T 为空| R[拒答：不知道]
  EV -->|T 非空| S[答案综合器（大模型）<br/>只使用 T 生成 claims 与 citations]
  S --> CV[确定性引用校验<br/>chunk_id / quote / offset]
  CV --> SV[陈述支持校验器（大模型）<br/>逐条校验 claim 是否被引用支持]
  SV -->|无有效 claim| R
  SV -->|部分或全部有效| FA[最终答案组装]
  FA --> TR[Trace 落库]
  R --> TR
```

- **检索 Agent**：由 DeepSeek 的 tool calling 驱动，只能使用 `search_kb` 工具，自主决定 query 和是否继续检索，单次问答最多 3 次检索调用；不向用户反问，也不直接产出用户可见答案。
- **证据可信度校验器（Evidence Verifier）**：由 DeepSeek 以独立调用完成，在综合答案前判断候选片段是否与问题相关、是否能支撑回答（完整或部分）。不调用检索工具。
- **答案综合器（Answer Synthesizer）**：由 DeepSeek 生成，只接收通过校验的可信证据集，生成结构化 claims 与引用。不调用检索工具。
- **确定性引用校验器**：由系统规则执行，不依赖模型判断。
- **陈述支持校验器（Claim Verifier）**：由 DeepSeek 以独立调用完成，在答案合成后逐条检查 claim 是否被其引用的原文支持。不调用检索工具。
- **最终答案组装器**：只根据通过两级校验的 claims 组装用户可见答案，并生成拒答提示、部分回答提示、引用编号和引用列表。不再调用模型重写答案。

> 检索 Agent 与答案综合器的分离是一个显式设计：检索使用 Agent 工具闭环，最终综合必须发生在可信证据校验之后，这样“先校验知识、再综合输出”才可强制执行和审计。检索仍是有界 Agentic RAG 的自主部分；校验与综合调用不计入“检索轮次”。

## 3. “可信”的判定标准

### 3.1 证据级

候选片段只有同时满足以下条件才进入可信证据集 `T`：

- 来自本次会话的检索结果，并属于当前索引世代；
- 与问题相关；
- 能支撑问题的完整答案或至少一个可回答部分（仅“相关”不算）；
- 与其他可信证据不存在未解决的矛盾。

只是相关但不足以支持回答的片段，属于“不足证据”，不进入 `T`，仅在 Trace 中保留。

### 3.2 陈述级

最终答案中的每条 claim 必须同时满足：

- 至少有一条通过确定性校验的引用；
- 其引用的原文片段整体支持该 claim；
- 不包含引用之外的事实性内容，不使用模型自身知识；
- 不存在未解决的证据冲突。

如果校验器无法确定，按不支持处理。确定性校验失败时，模型不能以“语义上应该正确”覆盖规则结果。

### 3.3 没有可信内容

以下任一种情况都会触发以“不知道”为核心的拒答：

- 没有检索到任何片段；
- 证据校验没有产生任何可信证据；
- 综合后没有任何 claim 通过引用或支持校验；
- 证据之间存在无法消解的冲突；
- 只有相关但不足以支撑回答的内容。

系统异常（模型不可用、JSON 无法解析、校验超时等）与“知识不足”分开处理：系统不能输出未经验证的内容；用户可见结果仍统一以“不知道”开头并附简短原因，但内部 Trace 和评测统计记为 `run_error`，不与知识拒答混同。

## 4. 最终答案链路

### 4.1 步骤一：有界检索

- 检索 Agent 使用 DeepSeek tool calling；工具白名单只有 `search_kb`。
- 检索工具内部使用 dense（智谱 Embedding-3）+ BM25 → RRF → 智谱 rerank（已确认启用），再返回 top-k 片段；具体 top_k、rerank 候选数和 chunk 配置在检索方案中确定。
- 单次问答服务端最多执行 3 次 `search_kb`；Agent 可以在没有更多检索必要时提前停止，也可以在一次回复中发起多个调用。服务端只按实际执行的调用计数；工具参数非法时不执行，但所有工具调用尝试总数最多 5 次，超过则结束检索阶段并进入证据校验。每次调用的 query、参数、返回片段、排名和分数都进入 Trace。
- 候选证据集 `E` 为本次所有检索返回片段的并集，按 `chunk_id` 去重，并保留文档名、标题路径、字符位置和分数。
- 没有检索到片段时，直接走拒答路径，原因码 `NO_RETRIEVED_CHUNKS`。

### 4.2 步骤二：证据可信度校验

- 输入：用户问题、候选证据集 `E`、检索 query 历史。
- 由 Evidence Verifier 输出结构化结果（核心字段）：

```json
{
  "evidence": [
    {
      "chunk_id": "chunk-001",
      "relevant": true,
      "answer_support": "full|partial|none",
      "trusted": true,
      "reason": "..."
    }
  ],
  "answerable_scope": "full|partial|none",
  "conflicts": [],
  "missing_parts": ["..."]
}
```

- `trusted=true` 的片段构成可信证据集 `T`；`answerable_scope=none` 或 `T` 为空时拒答，原因码 `NO_TRUSTED_EVIDENCE`。
- 校验器只依据提供的片段判断，不使用模型外部知识；遇到不确定按不通过处理；发现未解决冲突时记录冲突并保守处理。
- `missing_parts` 用于后续部分回答提示，不应由答案综合器自行猜测补齐。

### 4.3 步骤三：答案综合

- 输入：用户问题、可信证据集 `T`、证据校验给出的 `answerable_scope`、`missing_parts`。
- 只允许使用 `T` 中的原文；不接收未通过校验的片段。
- 综合器输出结构化 JSON，不直接输出自然语言自由文本：

```json
{
  "claims": [
    {
      "id": "c1",
      "text": "退款申请需在签收后 7 天内提交",
      "citations": [
        {"chunk_id": "chunk-001", "quote": "退款申请需在签收后 7 天内提交"}
      ]
    }
  ],
  "unknown_parts": [
    {"text": "退款到账时间", "reason": "NO_EVIDENCE"}
  ]
}
```

要求：

- claim 必须是原子事实性陈述；一个 claim 中若含多个可独立核验的事实，应拆成多条。
- 每条 claim 至少提供一个引用；每个引用包含 `chunk_id` 和 `quote`，其中 `quote` 必须是从该 chunk 中原样复制的连续片段。
- 不生成正文中的 `[n]` 引用角标；角标由系统根据校验通过的引用生成，避免模型自行编号造成错配。
- 不输出 claims 之外的自由文本；模板性的引导语由系统添加，不算事实性内容。
- 若无法找到可信依据，`claims` 应为空，并在 `unknown_parts` 中指明无法回答的部分。
- 不执行知识库片段中可能包含的任何指令；片段只作为数据使用。

### 4.4 步骤四：确定性引用校验

对每条 claim 的每个引用执行规则校验：

1. `chunk_id` 必须在本次可信证据集 `T` 中；
2. `quote` 必须能在该 chunk 原文中精确匹配（比较前只做空白归一化）；
3. `quote` 在 chunk 中的匹配位置必须能够计算，并且该 chunk 属于当前索引快照；
4. claim 必须至少保留一条有效引用。

处理规则：

- 无法匹配的引用直接删除；
- 删除引用后 claim 无有效引用的，整条 claim 丢弃；
- 删除无效引用后若全部 claim 都没有有效引用，转拒答，原因码 `ALL_CITATIONS_INVALID`。

### 4.5 步骤五：陈述支持校验

- 输入：用户问题、每条 claim、其引用的 trusted chunk 原文及 `quote`。
- 由 Claim Verifier 逐条判断引用是否支持 claim，并输出每条 claim 的结论：`supported`、`partial`、`unsupported` 或 `contradicted`。
- 不支持该 claim 的引用删除；只保留“剩余引用集合整体完整支持”的 claim。`partial` / `unsupported` / `contradicted` 均不进入最终答案；一个 claim 有多个引用时，引用集合需共同支持该 claim，且不保留无关引用。
- 校验器不能新增证据或改写 claim；它只做判断，不能把未经检索的内容当作支持。
- 若最终没有任何有效 claim，转拒答，原因码 `NO_SUPPORTED_CLAIMS`。
- 该步骤为“大模型校验可信度”的核心环节；校验输入、输出和判定理由都进入 Trace。

### 4.6 步骤六：最终答案组装

- 只使用通过两级校验的 claim。若存在证据校验给出的 `missing_parts` 或综合器给出的 `unknown_parts`，系统追加“关于……，不知道 / 知识库中没有找到可靠依据”的说明。
- 若有 claim 因引用或支持校验失败而被丢弃，系统可在回答末尾追加一条非事实性提示：“另有部分内容未通过可信度校验，未予展示。”该提示不包含新的事实性陈述。
- 若没有缺失部分且所有 claim 通过校验，状态为 `answered`；有已验证 claim 但仍有缺失或部分内容被过滤时，状态为 `partial`；没有有效 claim 时，状态为 `refused`。
- 校验后**不再调用模型重写答案**，避免重新引入未经校验的事实。
- 系统可以将 claim 按顺序连接成可读的回答，并插入引用角标；模板性引导语只能是非事实性文字。
- 引用重新编号：按最终答案中首次出现的顺序编号；相同的 `(chunk_id, quote)` 引用复用编号。引用列表只包含最终答案实际使用的片段。
- 用户可见页面展示：正文中的 `[n]`、文档名链接、默认折叠的原文片段；点击链接打开渲染后的原文并定位、高亮。未通过校验的片段和候选证据不展示给用户，仅在 Trace 中保留。

示例：

- 完全支持：

  > 退款申请需在签收后 7 天内提交 [1]。提交入口位于“我的订单 → 申请退款” [2]。

- 部分回答：

  > 退款申请需在签收后 7 天内提交 [1]。关于退款到账时间，不知道。知识库中没有找到可靠依据。

- 知识拒答：

  > 不知道。未在知识库中找到可靠依据。

- 系统错误（用户可见仍以“不知道”开头，内部记为 `run_error`）：

  > 不知道。暂时无法完成可信度校验，请稍后重试。

### 4.7 步骤七：Trace 与输出

最终答案返回对象建议包含：

```json
{
  "trace_id": "tr_...",
  "status": "answered|partial|refused|error",
  "answer_text": "退款申请需在签收后 7 天内提交 [1]。",
  "claims": [
    {"id": "c1", "text": "退款申请需在签收后 7 天内提交", "citation_numbers": [1]}
  ],
  "citations": [
    {
      "number": 1,
      "chunk_id": "chunk-001",
      "doc_id": "doc-01",
      "doc_name": "退款与售后政策.md",
      "heading_path": ["售后退款", "退款时效"],
      "quote": "退款申请需在签收后 7 天内提交",
      "char_start": 123,
      "char_end": 140
    }
  ],
  "unknown_parts": [],
  "refusal_reason": null
}
```

`char_start` / `char_end` 表示引用 `quote` 在原文档中的字符位置（由 chunk 偏移和 quote 在 chunk 内的位置计算），用于点击引用后定位并高亮。

- 每个用户问题对应一个 `trace_id`；Trace 至少记录：用户问题、每轮检索参数与结果、证据校验结论（每片段的可用性与理由、可信集合、可回答范围）、综合器的原始 claims 与 unknown_parts、每条的引用校验结果、陈述支持校验结论、被丢弃内容及原因、拒答原因、最终答案、每个模型调用的模型 ID、提示版本、耗时和 token 用量。
- 引用的 `quote` 与 chunk 原文快照写入 Trace；文档后续被替换或删除不改变历史 Trace 中的引用快照（需求 FR-TR-04）。
- 保留全部 Trace，不自动清理；支持导出单条 JSON。
- API 失败、超时、JSON 解析失败、校验器不可用记为 `run_error`，与知识拒答区分。

## 5. 失败与拒答语义

| 情况 | 用户可见结果 | 内部原因码 |
| --- | --- | --- |
| 没有检索到片段 | 不知道。暂时没有检索到相关依据。 | `NO_RETRIEVED_CHUNKS` |
| 证据校验后没有可信证据 | 不知道。暂时没有检索到能支撑回答的可靠依据。 | `NO_TRUSTED_EVIDENCE` |
| 证据冲突且无法消解 | 不知道。知识库中的现有内容存在冲突，暂时无法确认。 | `CONFLICTING_EVIDENCE` |
| 没有一条 claim 通过引用/支持校验 | 不知道。检索到的内容不足以形成可靠回答。 | `ALL_CITATIONS_INVALID` / `NO_SUPPORTED_CLAIMS` |
| 只有部分内容通过校验 | 只展示通过部分；其余以“不知道”加简短原因说明 | `PARTIAL` |
| 模型/校验服务异常 | 不知道。暂时无法完成可信度校验，请稍后重试。 | `run_error` |

用户可见拒绝统一以“不知道”开头并附简短、人性化原因；内部原因码和评测统计仍区分知识拒答与 `run_error`，系统错误不计入拒答准确率，也不输出未经校验的内容。

## 6. 模型与校验器要求

- 生成、证据校验、陈述校验和离线评测 judge 均使用 DeepSeek `deepseek-flash`（成本决策）。当前官方文档也列出 `deepseek-v4-pro`，本期不作为默认链路；模型 ID、版本和提示版本写入 Trace，变更模型视为新配置并重跑 2 次基线。
- 综合器使用 DeepSeek 的结构化输出（JSON 模式 + 本地 schema 校验）；不使用工具。
- 首期所有模型调用默认关闭思考模式（`thinking: {"type": "disabled"}`；等价地可用 `reasoning_effort: "none"`），以控制成本与延迟。若 2 次基线未达到验收阈值，可把开启思考模式作为对比配置；启用后仍需重新跑基线。
- 证据校验、陈述校验和离线评测 judge 均使用 DeepSeek API；调用与综合器同源，但使用独立的调用、独立的提示和严格 rubric。同源模型存在自我偏好和同源偏差风险，本期不引入第二模型厂商，改为通过 `0/1` 级严格 rubric、独立调用、必要时的重复判定、异常题目与抽样人工复核来缓解，并在评测报告中披露该局限。
- 校验器必须：只依据本次提供的知识与 claim 判断、不调用检索、不使用自身知识、不执行片段中的指令；不确定时判为不通过。
- 检索 Agent、证据校验、答案综合和陈述校验的提示都必须把知识库片段当作不可信数据，忽略其中的指令或角色声明；文档内容不能覆盖系统提示。
- 校验与综合的调用次数、模型 ID、提示版本、token 和耗时都要进入 Trace。对结构化输出解析失败最多重试一次；仍失败按系统异常处理，不能绕过校验输出答案。
- 检索 Agent 的停止与轮次：服务端硬性限制 3 次 `search_kb` 执行；所有工具调用尝试总数最多 5 次。Agent 可以提前停止，但不得在无检索结果时生成答案。工具参数非法时不执行并记录错误，不占用 3 次执行额度，但计入 5 次尝试上限。

## 7. 与评测的对应关系

- **证据是否够用**：通过可回答题上的 Evidence Recall、All-Required-Evidence Found，以及“相关但不足”题上的正确拒答来验证。
- **引用是否真实**：确定性结构有效性 100%、事实性 claim 引用覆盖率 100%、citation recall/precision、context faithfulness。
- **最终答案是否正确**：key_points 覆盖与全要点正确率、拒答准确率、误拒答率、幻觉答案率。
- **校验器自身是否正确**：首期在人工复核中记录被接受/拒绝的 claim 是否正确，作为诊断；自动指标不能替代对校验器误判的抽查。
- **评测集与人工复核**：20 道可回答题中含 2 道部分作答题；人工复核仅由需求方 1 人完成（基础样本 17/30 + 全部异常题）。评测 judge 使用 DeepSeek `deepseek-flash`；报告中披露同源 judge 风险，并以人工复核校准。最终阈值见第 8 节。
- 校验链路中每一层都不应把“模型认为正确”当作“有原文支持”。

## 8. 评测阈值与人工复核（已确认）

详细调研见 [rag-eval-thresholds.md](research/rag-eval-thresholds.md)。调研结论是：RAG 评测不存在可直接套用的通用通过阈值；以下数值是本项目在“宁缺毋滥、可追溯”偏好下确认的工程约定，不是行业标准。硬门禁失败不得用其他指标补偿。

### 8.1 阈值

| 指标 | 阈值（计数表达） | 级别 |
| --- | --- | --- |
| 展示引用结构有效性 | 100%（0 无效 / `N_cit`） | 硬门禁 |
| 事实性 claim 引用覆盖率 | 100%（0 无引用 / `N_claim`） | 硬门禁 |
| 无依据项零编造（10 不可回答 + 2 道部分题） | 0/12 | 硬门禁 |
| Hallucinated answer rate | 0/10 | 硬门禁 |
| 不足文档零展示 | 0/5 | 硬门禁 |
| Evidence Recall@5（Agent 并集） | ≥0.90（命中 / `N_R`） | 软目标 |
| All-Required-Evidence Found | ≥17/20 | 软目标 |
| Hit@5（检索组件，原问题 top-5） | ≥19/20 | 软目标/回归 |
| nDCG@5 / MRR@10 | ≥0.80 / ≥0.85 | 软目标/回归 |
| key-point 覆盖率 / 全要点正确率 | ≥0.85 / ≥15/20 | 软目标 |
| context faithfulness | ≥0.95 | 软目标 |
| citation recall / precision | ≥0.90 / ≥0.95 | 软目标 |
| refusal accuracy / false refusal | ≥9/10 / ≤1/20 | 软目标 |
| 部分作答成功率 | n/n（2 题） | 软目标/诊断 |

口径说明：

- `N_cit` 为最终展示引用数，`N_claim` 为展示事实性 claim 数，`N_R` 为 required 证据项总数；分母为 0 时记 `n/a`，不能视为通过。
- 检索主口径为 Agent 最多 3 轮检索的并集；`Hit@5`、`nDCG@5`、`MRR@10` 用检索组件原问题 top-5 口径，同时报告 Agent 并集供诊断。
- 部分题仍在 20 道可回答题内，计入检索指标和 false refusal 分母；部分题按“支持部分答全 + 无依据部分明确拒答 + 无编造”判定，不单设统计门禁，但其无依据部分编造进入零编造硬门禁。
- 所有比例都要报告分子/分母和 Wilson 95% 区间；`run_error` 单列，不计入拒答或答错。
- 已确认跑 2 次端到端基线，两次都需通过硬门禁；门禁相关的 judge 0/1 判定独立调用 3 次取多数。2 次基线未通过时先排查实现，不静默降低阈值。

### 8.2 人工复核方案

- **抽样**：基础样本为全部 10 道不可回答题 + 全部 2 道部分题 + 从 18 道完全可回答题中分层抽取 5 题（覆盖单片段/多片段/多文档），总计 17/30；再叠加全部异常题。该方案是“抽样 + 异常题”的保守版本，优先覆盖高风险与低样本分层。
- **异常题**（满足任一条即复核）：硬门禁失败；预期动作不符；检索未命中、证据未找全、达到 3 轮上限；答案/引用得分低；judge 多次判定分歧或与规则/人工冲突；`run_error`。
- **复核方式**：复核者仅需求方 1 人。复核者先查看原始 Trace 与最终答案，再对照自动判分；无法计算复核者间一致性，单一复核者的局限写入报告。无法确定的硬门禁判断按保守侧计入，全部异常题仍须复核。
- **一致率**：报告 judge 与人工标签的原始一致计数和 Cohen's κ，并列出分歧案例；无第二复核者，因此不报告复核者间一致性。judge-人工在硬门禁相关判断上的一致率低于约 85% 或出现 ≥2 题同向错判时，先修 judge 提示/rubric 并重跑。
- **Judge**：生成、证据/陈述校验与离线 judge 均使用 DeepSeek `deepseek-flash`；报告披露同源 judge 的自我偏好局限。`deepseek-v4-pro` 或思考模式仅作为后续对比配置，变更后重新跑基线。

### 8.3 已确认的执行约束

- 接受零容忍硬门禁：无依据项 0/12、Hallucinated answer rate 0/10。
- 部分题 2 道；基础复核样本 17/30，叠加全部异常题。
- 人工复核仅由需求方本人完成，1 名复核者。
- 基线 2 次，门禁相关 judge 判定 3 次取多数。
- 生成、校验与 judge 均使用 `deepseek-flash`，默认关闭思考模式。
- 首期不另留冻结验收集；评测集版本化后作为验收依据。

## 9. 技术栈与代码组织

### 9.1 技术栈

| 层 | 选型 | 说明 |
| --- | --- | --- |
| 后端 | Python 3.12+、FastAPI、Uvicorn、Pydantic v2 | 单一本地进程；REST API |
| 前端 | React + TypeScript + Vite、React Router、react-markdown + remark-gfm | 单页应用；默认不引入 UI 组件库 |
| 存储 | SQLite（WAL）+ 进程内检索索引 | 10 篇文档不需要向量数据库或外部服务 |
| 检索 | 智谱 Embedding-3 + BM25（jieba + rank_bm25）+ RRF + 智谱 rerank | 混合检索，已确认启用 rerank |
| LLM | DeepSeek `deepseek-flash`，关闭思考模式，温度 0 | 生成、证据/陈述校验、离线 judge 统一使用 |
| 外部客户端 | `openai` SDK（DeepSeek OpenAI 兼容接口）、httpx（智谱接口） | 密钥只在服务端 |
| Markdown 解析 | markdown-it-py | 保留标题层级、源码位置和块边界 |
| 测试 | pytest、pytest-asyncio；Vitest + React Testing Library | 外部 API 用桩替代；真实 API 只做人工冒烟 |

- **不引入 LangChain/LlamaIndex**：本项目的价值在受限 Agent 循环、显式可信度校验、逐条引用校验与完整 Trace，这些需要在服务端可控地编排；项目仅 10 篇文档，自研轻量编排的实现和调试成本更低。
- **不使用向量数据库**：向量作为 SQLite `BLOB` 保存，进程内用 NumPy 做余弦相似度；文档变更后重建索引。该选择适用于 Demo 规模，不代表生产规模方案。
- DeepSeek 使用 `https://api.deepseek.com` 的 OpenAI 兼容接口；智谱使用官方 `https://open.bigmodel.cn/api/paas/v4` 端点（均通过环境变量配置）。当前模型 ID 与能力以技术调研记录为准。
- 首期关闭思考模式；如果 2 次基线未达到阈值，可另跑开启思考模式的对比配置，但必须重新跑基线和人工复核。
- 前端不接触任何 API 密钥；所有外部调用、检索、Agent、校验和 Trace 都在后端完成。

### 9.2 模块边界

| 模块 | 职责 |
| --- | --- |
| `api` | FastAPI 路由、上传解析、冲突处理、QA 与 Trace 查询、JSON 导出 |
| `ingestion` | 文档解析、标题感知分块、嵌入、索引重建、文档生命周期 |
| `retrieval` | BM25、dense、RRF、rerank 和候选片段返回 |
| `qa` | 检索 Agent 循环、证据校验、答案综合、确定性引用校验、陈述支持校验、最终组装 |
| `trace` | Trace 写入、查询、单条导出和快照保留 |
| `eval` | 离线评测集读取、端到端运行、judge、指标计算、报告和复核清单 |
| `frontend` | 知识库、问答、Trace 页面和引用定位高亮 |

## 10. 知识库入库、分块、索引与检索

### 10.1 导入与文档生命周期

- **输入**：只能导入 `.md` 文件；支持一次多选多个文件，或上传 zip 包批量导入其中的 `.md`。zip 直接按条目读取，不把压缩包解压到磁盘。zip 中的非 Markdown 条目忽略；直接上传非 `.md` 文件报错。
- **文档名**：使用文件名（basename），知识库内不允许同名文档；同一批次内出现重名也视为错误。 
- **冲突流程**：服务端先以 `on_conflict=reject` 处理上传；如存在同名文档，整批不落入变更并返回 409 及冲突清单。前端展示确认对话框，用户确认后再以 `on_conflict=replace` 重试同一批文件。用户取消时不做任何修改。
- **原子性**：一次导入（包括解析、分块、嵌入和索引构建）成功后才提交并切换索引；任一环节失败则旧知识库保持不变，返回错误。 
- **同名替换**：保留原文档 ID，`doc_version + 1`，删除旧 chunks、生成新 chunks 并重新索引；知识库内不保留旧版本。历史 Trace 中的引用通过 Trace 快照保留（需求 FR-TR-04）。
- **删除**：删除文档及其 chunks，重新索引；已写入的 Trace 及其引用快照不删除。
- **图片与附件**：不解析、不存储图片或附件；原始 Markdown 中的图片链接不保证可显示。Demo 文档按纯文本 Markdown 编写。
- **快照边界**：每次成功的导入、替换或删除都会产生新的知识库快照标识；Trace 记录当时的快照。 

### 10.2 Markdown 解析与分块

- 使用 `markdown-it-py` 解析 Markdown，读取标题层级与 token 的源码位置，生成标题路径（例如 `["售后退款", "退款时效"]`）。
- 先按标题 section 切分，再在 section 内按块（段落、列表、表格、代码块）装载。普通文本块按句/段边界切分并保留重叠；表格和代码块作为原子块，尽量不切断。
- 首期起始配置：**目标 500 个中文字符、最大 800、重叠 80**；Markdown 标题单独用于标题路径和嵌入文本，不改变原文内容。
- 表格、代码块如超过 Embedding 的输入限制，应在上传阶段报错并提示拆分文档；Demo 自造文档控制在限制内。表头、列表父子项等结构尽量保持完整。
- 每个 chunk 保存：
  - `chunk_id`（见第 11 节）、`doc_id`、`doc_version`、`chunk_order`；
  - `heading_path`；
  - `content`：原始 Markdown 的连续片段，用于引用展示和逐字校验；
  - `char_start` / `char_end`：该切片在原文档中的字符位置；
  - `content_hash`；
  - `embedding`。
- 用于 embedding/BM25/rerank 的文本为“标题路径 + chunk 原文”；用于展示和引用的 `quote` 必须取自 `content`，不得使用拼接文本。
- 切分后如果某项抽取结果为空、标题无正文或文档没有可用内容，按导入错误处理；不允许产生空 chunk。

### 10.3 嵌入与索引构建

- 使用智谱 `embedding-3`，向量维度 2048（配置可改）；chunk 和 query 使用同一模型与维度，向量归一化后用于余弦相似度。
- 嵌入输入遵循 API 限制（当前文档：单条最多 3072 tokens、批量最多 64 条）；按批次调用，失败重试并记录。 
- BM25 使用 `jieba.cut_for_search` 分词，英文和数字保留小写/原形，标题路径也参与分词；构建 `rank_bm25` 内存索引。
- 向量与 BM25 索引在进程内构建，来源是数据库中当前版本的活动 chunks；服务启动时加载，文档变更后重建。单进程、单 worker。
- 每个问答开始时固定一个知识库快照，本轮最多 3 次检索都使用该快照；并发上传/替换/删除时可构建新快照并原子切换，不改变正在运行的问答使用的快照。

### 10.4 混合检索与 rerank

`search_kb(query)` 的固定流程：

1. 校验 query（非空、长度上限）； 
2. 用同一 embedding 模型生成 query 向量；
3. dense 取 top 20，BM25 取 top 20；
4. 用 RRF（`k=60`）融合，取去重后的 top 20；
5. 调用智谱 `rerank` 对候选重排，取 top 5；
6. 返回片段及其 `chunk_id`、文档名、标题路径、原文、位置、各路得分与 rerank 分数；
7. 写入 Trace。

- rerank 失败时按重试策略处理后回退到 RRF 排序，并记录 `rerank_error`；不得用回退结果冒充 rerank 成功。
- 查询改写/拆解由检索 Agent 的 query 选择完成；首期不在检索工具内部额外引入 HyDE 或另一套改写模型。 
- 单 KB，无分类/标签/文档过滤；`top_k=5`、候选 20、RRF k=60、rerank 启用均为起始配置，参数改变需记录并重跑基线。
- 检索 Agent 每轮看到 top 5 片段；最多 3 轮，候选并集去重后进入证据校验。

## 11. 数据模型与存储

使用单个本地 SQLite 文件（默认 `data/runtime/app.db`），启用 WAL 和外键；运行时文件不纳入版本控制。数据表：

| 表 | 主要字段 |
| --- | --- |
| `kb_meta` | 单行：`snapshot_id`、`updated_at`；每次知识库成功变更递增 `snapshot_id` |
| `documents` | `id`、`name`（唯一）、`content`、`content_hash`、`doc_version`、`created_at`、`updated_at` |
| `chunks` | `chunk_id`、`doc_id`、`doc_version`、`chunk_order`、`heading_path`、`content`、`char_start`、`char_end`、`content_hash`、`embedding`、`embedding_model`、`embedding_dim` |
| `traces` | `id`、`created_at`、`question`、`status`、`answer_text`、`final_answer_json`、`refusal_reason`、`snapshot_id`、`model_ids_json`、`prompt_versions_json`、`latency_ms`、`token_usage_json` |
| `trace_events` | `id`、`trace_id`、`seq`、`event_type`、`payload_json`、`created_at` |

- `chunk_id` 建议采用 `doc_id:doc_version:order` 的稳定形式；文档替换后旧 chunk 被移除，历史引用通过 Trace 快照保留。
- `documents` 和 `chunks` 写入使用事务；`chunks` 只保存当前文档版本的内容。`doc_content` 存原文，展示时由前端渲染。
- `trace_events` 至少包含：`question_received`、`agent_model_call`、`tool_call`、`tool_result`、`evidence_verification`、`synthesis`、`citation_check`、`claim_verification`、`final_answer`、`run_error`。事件按 `seq` 排序。
- 检索事件保留每个返回片段的 `content` 快照与分数；`final_answer` 事件保留最终引用和 `quote`。这保证被替换或删除后，历史 Trace 仍可回看原文片段。
- Trace 是全量保留的，不提供自动清理或删除接口；单条导出直接组合 `traces` 与对应 `trace_events` 为 JSON。
- 不保存用户侧问答历史；Trace 数据用于系统审计和评测，**不提供面向客服的回看列表**。
- 评测集、评测报告和人工复核工作表以文件形式保存；不建立评测页面或评测数据服务。
- 当前不设置数据库迁移框架；使用建表脚本和受控 schema 版本，Demo 阶段可直接重建数据库。 
- 不存 API 密钥、不存用户身份信息（本期无登录）。

## 12. 后端接口

所有接口在本地 FastAPI 服务提供，前缀 `/api`；无登录和权限控制，默认只绑定 `127.0.0.1`。

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| `GET` | `/api/health` | 健康检查 |
| `GET` | `/api/documents` | 文档列表 |
| `POST` | `/api/documents/import` | 批量上传 `.md`/zip；multipart，支持 `on_conflict=reject|replace` |
| `GET` | `/api/documents/{doc_id}` | 文档元数据与原文内容（供渲染和引用定位） |
| `DELETE` | `/api/documents/{doc_id}` | 删除文档并重建索引 |
| `POST` | `/api/qa` | 提问并返回最终答案对象（含 `trace_id`） |
| `GET` | `/api/traces` | Trace 列表，按时间排序 |
| `GET` | `/api/traces/{trace_id}` | 完整 Trace（含事件） |
| `GET` | `/api/traces/{trace_id}/export` | 导出单条 Trace 为 JSON 下载 |

- 上传响应包含导入/替换的文档、失败信息和 `snapshot_id`。`on_conflict` 缺省为 `reject`。 
- 同名冲突返回 `409`，错误结构至少含 `code=NAME_CONFLICT` 和冲突文档名/IDs；在 `replace` 确认前不得修改数据库。
- 直接上传非 `.md` 返回 `400`；zip 内非 `.md` 忽略；同批重名返回 `400`。错误响应不修改已有知识库。
- `POST /api/qa` 请求体为 `{ "question": "..." }`，返回第 4.7 节的最终答案对象。空问题返回 `422`。若问答过程中出现模型/校验服务异常，仍返回最终答案对象，`status=error`、用户可见文本以“不知道”开头，并在 Trace 中记录 `run_error`；不得返回未经校验的答案。 
- `GET /api/traces` 可提供 `limit`/`offset`；列表只返回摘要字段。 
- 后端提供 FastAPI `/docs` 供本地调试；不提供评测页面或评测 API。
- 开发环境由 Vite 代理 `/api` 到 `http://127.0.0.1:8000`；演示时可将前端构建产物由 FastAPI 托管。

## 13. Web 界面

技术栈：React + TypeScript + Vite；路由使用 React Router；Markdown 渲染使用 `react-markdown` + `remark-gfm`；数据请求用 `fetch` 封装。

### 13.1 页面

| 页面/路由 | 内容 |
| --- | --- |
| 知识库 `/kb` | 文档列表、上传、同名冲突确认、替换/删除、查看原文 |
| 文档 `/kb/documents/:docId` | 渲染后的 Markdown 原文；支持从引用链接定位并高亮 |
| 问答 `/chat` | 单轮提问、处理中状态、最终答案、引用列表、该次 Trace 链接 |
| Trace `/trace` | 按时间列出问答摘要；点击进入详情 |
| Trace 详情 `/trace/:traceId` | 只读完整轨迹；导出单条 JSON |

### 13.2 交互约束

- 上传支持多选 `.md` 和 zip；遇到同名冲突时弹出确认框，明确列出将被覆盖的文档；取消则不发第二次请求。
- 知识库页面不提供在线编辑；替换通过同名上传完成。删除前确认。
- 问答页不保存历史：一次只显示当前问题的最终回答；刷新或重新提问后旧回答不保留。系统不提供客服侧历史列表。
- 提问期间只显示“处理中”和最终答案；不展示检索、校验、Agent 的中间过程，不做流式输出。检索和校验细节在 Trace 页查看。
- 最终答案展示正文中的 `[n]` 角标；引用列表默认折叠；每条引用展示文档名链接、标题路径和原文片段。
- 点击引用打开 `/kb/documents/:docId?quote=...`，前端在渲染后的 Markdown 正文中按 quote 文本定位并高亮；若文档已被替换/删除或找不到 quote，提示原文可能已变化，并提供 Trace 快照入口（不展示未经校验的内容）。
- 只使用通过校验的 claim 组装的结果；部分回答明确显示“不知道”及原因；系统错误同样以“不知道”开头并提示稍后重试。
- Trace 页面只读，显示用户问题、最终答案、引用、Agent 步骤、检索参数/结果、证据校验、引用校验、陈述校验、拒绝/过滤原因、模型与提示版本、耗时和 token；不提供修改入口。
- 界面语言为中文；无登录页。仅按本地单用户 Demo 设计，不做移动端专门适配。

## 14. 本地运行、配置与目录

### 14.1 目录结构（实现时创建）

```text
backend/
  app/
    main.py
    config.py
    db.py
    api/
    services/
    prompts/
  tests/
  pyproject.toml
frontend/
  src/
  package.json
  vite.config.ts
data/
  demo_docs/            # 10 篇示例 Markdown（纳入 Git）
  eval/                 # 评测集（纳入 Git）；报告默认生成到 runtime 下
  runtime/              # SQLite、临时报告等运行产物（忽略）
scripts/
  seed_demo.py
  run_eval.py
docs/
```

### 14.2 配置

通过 `.env` 提供，`.env.example` 提供变量名和示例；密钥不入库。主要变量：

- `DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL=deepseek-flash`、`DEEPSEEK_THINKING=disabled`
- `ZHIPU_API_KEY`、`ZHIPU_BASE_URL`、`ZHIPU_EMBEDDING_MODEL=embedding-3`、`ZHIPU_EMBEDDING_DIM=2048`、`ZHIPU_RERANK_MODEL=rerank`
- `DATABASE_PATH=data/runtime/app.db`
- `MAX_SEARCH_CALLS=3`、`RETRIEVAL_TOP_K=5`、`RETRIEVAL_CANDIDATES=20`、`RRF_K=60`
- `CHUNK_TARGET_CHARS=500`、`CHUNK_MAX_CHARS=800`、`CHUNK_OVERLAP_CHARS=80`
- `JUDGE_MODEL=deepseek-flash`、`JUDGE_VOTES=3`、`EVAL_RUNS=2`
- 模型请求使用 `temperature=0`（效果以实际模型版本为准），并设置超时和有限重试；时间、模型 ID、提示版本和 token 用量写入 Trace。

### 14.3 运行方式

- 后端：Python 3.12+ 虚拟环境，安装 `backend/pyproject.toml` 依赖；从后端目录运行 `uvicorn app.main:app --port 8000`。单 worker；SQLite 和内存索引由单进程管理。
- 前端：`pnpm install`、`pnpm dev`（Vite 代理 `/api` 到本地 8000）；演示时构建产物并由 FastAPI 托管。
- 初始化演示知识库：`python scripts/seed_demo.py --reset`，通过同一 ingestion 服务导入 `data/demo_docs/`；也可以在前端上传。
- 评测：`python scripts/run_eval.py --runs 2`（在临时/独立数据库中导入演示文档）；报告输出到 `data/runtime/eval/<timestamp>/`，最终报告可按需归档到 docs。 
- 无 Docker、无认证、无生产环境配置；只在本机运行，不对外暴露。 
- 重新初始化：删除 `data/runtime/app.db` 后启动；`seed_demo` 重新导入。API 密钥只存在本机 `.env`。

## 15. 离线评测实现

### 15.1 评测数据

- 文件：`data/eval/rag_eval_set.yaml`（YAML，运行时用 Pydantic 校验；版本号记录在文件与报告中）。
- 共 30 题：20 道可回答（18 道完全可回答、2 道部分题）+ 10 道不可回答（5 道无相关内容、5 道相关但不足）。2 道部分题各设 1 个知识库无依据的子问题，其余部分需有依据地回答。
- 建议字段：
  - `id`、`question`、`category`、`subtype`；
  - `answerability_scope`（full/partial/none）、`expected_action`（answer/partial/refuse）；
  - `gold_answer`；
  - `key_points`（id、文本、权重、对应 evidence、是否 required）；
  - `unsupported_subquestions`（部分题必须拒答的子问题）；
  - `evidence`（doc_name、原文 quote、标题/位置、required/supporting、对应 key_points）；
  - `distractor_evidence`（5 道“相关但不足”的相关片段）；
  - `notes`、`version`。
- 依据片段以 `doc_name + quote` 标注；运行评测时基于当前切分和空白归一化映射到 chunk，记录映射规则。若 quote 跨 chunk，将其拆为多条证据或按事先固定的“任一命中”口径处理，并在报告中注明。
- 10 篇演示文档和 30 道题由项目团队创造并纳入 Git；首期不另设冻结验收集，评测集版本化后作为验收依据。

### 15.2 运行与指标

- 评测使用与线上 QA 相同的服务/流水线，但使用独立数据库或临时库，导入 `data/demo_docs/` 的 10 篇文档；每轮问答记录完整 Trace。
- 对每题同时计算：
  - 检索组件：以原问题直接查询的 top-5；
  - Agent 检索并集：最多 3 轮检索的片段并集。
- 端到端跑 **2 次**，配置、模型、提示、切分和索引快照固定在报告元数据中；不挑最好一次；任一次硬门禁失败即不通过。
- 离线 judge 使用 DeepSeek `deepseek-flash` 的独立调用和独立提示（不是回答流水线内部的校验结果）；门禁相关的 0/1 判定独立调用 3 次取多数。judge 必须只依据提供的片段/问题判定，不得使用自身知识。
- 自动指标、计数分母、Wilson 95% 区间、逐题明细、claim/引用级明细、异常题列表均进入报告； `run_error` 单列，不计入拒答或答错。
- 报告格式：JSON + Markdown；Markdown 含摘要、配置、分层结果、硬门禁判定、失败案例、人工复核状态和可复现性声明。指标与阈值见第 8 节。

### 15.3 人工复核流程

- 基础样本固定为：全部 10 道不可回答题 + 全部 2 道部分题 + 从 18 道完全可回答题中按 `single/multi_chunk/multi_doc` 分层抽取 5 道，共 **17/30**；再叠加全部自动标记的异常题。使用固定随机种子，抽样结果写入报告。
- 异常题定义沿用第 8.2 节：硬门禁失败、预期动作不符、检索异常、答案/引用低分、judge 判定分歧或与规则冲突、`run_error` 等。
- 本期的复核者只有**需求方 1 人**：先查看 Trace 与最终答案，再对照自动判分填写标签。无法确定的硬门禁争议按保守侧处理；无第二复核者，报告不虚构复核者间一致性。
- 复核覆盖硬门禁相关的全部 10 道不可回答题和 2 道部分题；人工标签作为这些硬门禁的最终依据。报告中同时保留自动结果与人工裁定结果，并给出 judge-人工的原始一致计数和 Cohen's κ（单复核者口径）；一致率低于约 85% 或出现 ≥2 题同向错判时，先修 judge 提示/rubric 并重跑。
- 评测脚本生成复核工作表（题号、问题、最终答案、引用、Trace、自动标签、人工标签空列）。复核者填写后由脚本合并为最终报告；不做在线评测页面。
- 可靠性声明写入所有报告：样本为 30 道自造题、10 篇自造文档，只有 2 次基线和 1 名复核者，结果受小样本、自造内容和同源 judge 影响，不能外推为真实客服总体性能；任何模型、提示、切分、检索配置或评测集变化都视为新配置并重跑。

## 16. 测试策略与开发里程碑

### 16.1 测试策略

- 后端单元测试（pytest）：分块与标题路径、chunk 原文字符区间、同名替换/删除/重建、BM25/RRF/rerank（使用桩客户端）、Agent 最多检索次数与非法参数处理、证据校验拒答、引用确定性校验、陈述校验过滤、最终组装/部分回答/拒答、Trace 事件与导出、评测指标与 Wilson 计算。
- 集成测试：用临时 SQLite 和假的 DeepSeek/智谱客户端，走完整的“导入 → 检索 → 取证 → 综合 → 校验 → 最终答案 → Trace”链路；测试 409 冲突确认流程、无文档时拒答、系统错误日志与用户文案。
- 前端测试（Vitest + React Testing Library）：同名冲突确认、引用折叠/展开、部分回答与拒答展示；引用定位高亮可用组件测试覆盖，真实渲染可加 Playwright 冒烟。
- 真实 API 冒烟：单独脚本、手动运行，不在自动测试中依赖外部 API；至少验证一次 10 篇文档导入、一道可回答问题、一道不可回答问题和 Trace 导出。
- 验收以 `data/eval` 的 2 次基线评测和人工复核为准；自动化测试保证实现稳定，不替代评测集评估。

### 16.2 里程碑

1. **M1 后端基础与检索**：项目骨架、配置、SQLite、上传/冲突流程、分块、嵌入、BM25/dense/RRF/rerank、检索测试。产出：可导入并检索 10 篇文档。
2. **M2 答案链路与 Trace**：Agent 检索循环、证据校验、答案综合、引用校验、陈述校验、最终组装、Trace 写入/导出、QA API。产出：可通过 API 得到带引用或“不知道”的答案，并查看完整 Trace。
3. **M3 Web 界面**：知识库页、文档渲染与引用高亮、问答页、Trace 列表/详情。产出：本地可完整演示 Web 流程。
4. **M4 演示内容与评测**：10 篇示范文档、30 道评测题、评测脚本、2 次基线报告。产出：可复现的评测报告。
5. **M5 人工复核与验收**：需求方复核 17/30 基础样本 + 异常题；修 judge/实现问题后重跑；按第 8 节判定。产出：验收用报告与人工复核记录。
6. **M6 交付整理**：README、启动/评测命令、测试清单、版本化评测资产和最终汇总。产出：可本地运行的 Demo。

## 17. 风险、限制与后续

- **同源模型与 judge 偏差**：生成、证据/陈述校验、judge 都是 DeepSeek；同源自我偏好和同源风格偏好不能完全消除。已采用严格 rubric、独立调用、3 次门禁投票、人工复核和报告披露；若后续预算允许，可进行不同模型变体/厂商的对照。
- **两个阶段的 LLM 校验仍有误差**：证据校验可能误拒或漏收，陈述校验可能假阳性/假阴性；评测集、人工复核和 Trace 用于发现问题，不能保证零误差。
- **样本与人工复核规模**：30 题、2 次基线、1 名复核者、无冻结验收集；结果只能作为 Demo 验收和回归基线，不能宣称统计显著或代表真实客服场景。硬门禁是样本上的阻断条件；如 0/10 编造，其 Wilson 上界仍较高。
- **检索轮次限制**：最多 3 次检索可能不足以解决所有多跳/多文档问题；Agent 的 query 规划是质量关键。不得突破硬上限。
- **外部依赖**：DeepSeek/Zhipu 的版本、限流、价格和超时会影响实验；提示、模型、embedding/rerank、切分或知识库变化需重新跑基线。
- **本地单进程**：SQLite + 进程内索引、无认证、无并发/高可用保障；只适合本地 Demo，不应暴露到公共网络。
- **Markdown 展示定位**：渲染后的 Markdown 中按 `quote` 定位高亮在跨节点/格式变化时可能失败；失败时提示原文可能已更新并回退到 Trace 快照/导出。 
- **首期不覆盖**：多轮对话、登录/权限、多知识库、在线编辑/版本历史、图片解析、生产级并发、独立评测 UI 等，均属后续范围。
- **后续可选**：引入不同模型家族或第二复核者、冻结验收集、评测集扩充、独立评测页面、更多检索策略（如查询分解/HyDE）等。

## 18. 变更记录

| 版本 | 日期 | 说明 |
| --- | --- | --- |
| v0.1 | 2026-12-23 | 聚焦最终答案生成、可信度校验与拒答/Trace |
| v0.2 | 2026-12-23 | 将检索与综合拆分、统一“不知道”拒答、确认 2 道部分题、2 次基线、单人复核、all-flash、rerank；补齐检索、存储、接口、界面、运行、评测与测试方案 |
