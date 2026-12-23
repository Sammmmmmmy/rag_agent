# 技术调研结论：知识库 RAG 架构与评测方案

| 项目 | 内容 |
| --- | --- |
| 日期 | 2026-12-23 |
| 状态 | 调研结论；架构已确认，技术方案 v0.2 初稿已完成 |
| 输入 | [需求分析文档](requirements.md)、[RAG 架构调研](research/rag-architecture.md)、[RAG 评测调研](research/rag-evaluation.md) |
| 结论 | 采用 **有界 Agentic RAG（Bounded Agentic RAG）** + 强引用校验 + 分层离线评测 |

## 1. 结论摘要

1. **架构**：采用“有界 Agentic RAG”，而不是固定单轮 RAG 或 GraphRAG。DeepSeek 只通过 function calling 调用 `search_kb` 工具，单次问答最多 3 次检索调用；检索内部为“标题感知分块 + dense/BM25 混合检索 + RRF 融合 + 已启用的智谱 rerank”。
2. **引用真实性**：拆成三层处理——provenance（引用是否来自本次检索返回片段）、support（片段是否支持陈述）、completeness（是否存在无引用的事实性内容）。第一层必须由系统确定性校验；后两层由独立校验器与人工复核兜底。
3. **拒答**：不能只依赖提示词。检索、生成、校验三层共同拦截；无可靠依据或有效引用清零后，确定性拒答“不知道”，并记录原因。
4. **评测**：采用“检索 → 引用/忠实性 → 答案正确性与拒答”三层指标；30 题自建集用于机制验收和回归，不用于宣称统计意义的效果。建议报告计数、分母和 Wilson 区间，并安排人工复核。
5. **结论边界**：模型版本、是否启用 rerank、judge/校验模型选型、最终阈值等，留待技术方案阶段按基线评测决定。

## 2. 架构选择

### 2.1 方案比较

| 方案 | 与本项目的适配情况 | 结论 |
| --- | --- | --- |
| 固定 Advanced RAG（单轮检索） | 检索组件（改写、混合检索、rerank、引用）可直接复用，但只能固定检索一次，不满足“Agent 自主决定是否检索及次数”的要求 | 备选 / 降级方案 |
| 有界 Agentic RAG | 保留 Advanced 的检索质量控制，同时用工具调用实现受限自主检索；可约束轮次、记录 query、校验引用 | **推荐** |
| GraphRAG | 需要实体图构建与社区摘要；本项目只有 10 篇自造文档、以事实问答为主，收益低；摘要层的逐句引用回溯也更困难 | 不采用 |
| Self-RAG / CRAG | Self-RAG 依赖专门训练的 reflection token，外部 API 模型无法直接套用；CRAG 的网页回退超出“仅知识库、不得联网”的边界 | 借鉴思想，不整体采用 |

Modular RAG 的“检索、生成、增强模块化”是设计原则；本方案仍属于 Agentic RAG，但把自主性限制在可控的检索循环内，不引入多 Agent、开放式任务规划或外部联网。

### 2.2 推荐架构的数据流

```text
用户问题
  → 服务端创建 trace_id，载入模型/提示版本
  → DeepSeek Agent（仅注册 search_kb；最多 3 次检索调用）
  → search_kb：参数校验 → query 改写/拆分（如有）→ dense + BM25 → RRF →（可选 rerank）
  → 返回片段（chunk_id、文档名、标题路径、offset、分数）
  → 结构化生成：claims + citations
  → 系统校验：provenance → 语义支持 → completeness
  → 带引用回答 / 部分回答 / “不知道”
  → Trace 落库；引用快照保留；支持单条导出
```

### 2.3 组件设计

- **入库与分块**：Markdown 按标题层级切分，chunk 写入 `doc_id`、`chunk_id`、标题路径、字符 offset、内容哈希和索引世代；再按长度切分超长章节（工程起点建议 300–800 中文字、overlap 50–150，最终在评测集上校准）。表格尽量整表保留并重复表头。
- **检索**：使用智谱 Embedding-3 做 dense 检索，BM25 补足商品名、错误码、型号、数字等精确词，二者用 RRF 融合；可插拔接入智谱 rerank。候选片段必须保留稳定标识和原文，供引用校验与高亮定位使用。
- **Agent**：使用 DeepSeek Chat Completions 的 tool calling。只注册 `search_kb`；客户端校验工具参数；在服务端硬计检索次数；不注册任何联网工具。每轮 query 和检索结果进入 Trace。
- **最终输出**：使用 JSON 模式/结构化输出生成 `claims` 与 `citations`，服务端做 schema 与引用校验；最终面向用户渲染编号角标、文档链接和可折叠原文片段。
- **Trace**：每次问答记录模型、提示版本、每次工具调用、检索参数/结果、引用、校验明细、拒答原因、最终回答、耗时与 token；保存当时引用片段快照，支持单条 JSON 导出。
- **评测**：独立离线脚本复用同一问答流水线，读取自建评测集，输出整体指标和逐题明细（JSON、Markdown）。

### 2.4 必须的护栏

1. **工具白名单**：只注册 `search_kb`，不接入联网、文件、代码或其他工具。
2. **轮次硬上限**：由服务端计数，单次问答最多 3 次检索调用；建议按“实际检索调用次数”计数，而不是按 assistant 消息数。
3. **不澄清、不追问**：系统提示禁止 Agent 向用户提问；单次问答只输出一次最终回答。
4. **引用校验**：引用必须通过 chunk 白名单、quote 子串和 offset 校验；语义上是否支持该 claim 另行判定；任何一层失败都不得把引用展示给用户。
5. **无依据即拒答**：删除无效引用后没有可靠依据时，整题以“不知道”为核心拒答；部分有依据时只回答有依据部分，其余明确说“不知道 / 未找到依据”。
6. **不得自我补充**：禁止使用模型自身知识补充知识库外事实；相关但不足以支撑回答的片段仅保留在 Trace。
7. **异常与安全**：工具参数非法不执行；API 超时/失败记录为运行错误，不与正常拒答混淆；文档内容按不可信数据处理，防止其中的指令被当作系统指令执行。
8. **可复现**：在 Trace 和评测报告中记录模型 ID、提示版本、索引快照、评测集版本和检索配置。

## 3. 评测标准与首期方案

### 3.1 分层指标

**检索层**（在可回答题上计算）：`Hit@k`、`Recall@k`、`nDCG@k`、`MRR`，以及多依据题的标准依据是否全部找到（`All-Required-Evidence Found`）。需要同时报告：

- 检索组件：以原始问题为 query 的 top-k；
- Agent 实际检索：最多 3 轮检索返回片段的并集。

评测集的标准依据应保存原文 `quote` 和位置，避免只用 chunk id 标注；需固定切分、映射规则与知识库快照。首期建议 k=5，并另报 @3 和 MRR@10 作为诊断。

**引用与忠实性层**：

- 结构有效性：引用能解析到本次检索片段且 quote 可核对，要求 100%；这是系统可保证的硬门禁。
- 事实性陈述引用覆盖率：每条事实性 claim 至少有一个有效引用，要求 100%。
- `context faithfulness`：claim 是否被本次检索上下文支持。
- `citation recall / precision`：引用是否支持其对应 claim、是否存在无关引用；首期可参考 ALCE 的 NLI 式判定。

**答案与拒答层**：

- 以 `key_points` 要点评估答案正确性，报告“要点覆盖率”和“全要点正确率”；不以 BLEU/ROUGE 或字符串精确匹配作为主指标。
- `Refusal accuracy`：不可回答题是否正确以“不知道”为核心拒答，且不夹带无依据的事实性内容。
- `False refusal rate`：可回答题被整题拒绝的比例。
- `Hallucinated answer rate`：不可回答题中出现无依据事实性 claim 的比例。
- 部分作答与多跳题：记录有依据点覆盖率、无依据点是否明确拒答、依据是否找全；首期以逐题明细为主。

### 3.2 首期建议指标与阈值

| 类别 | 指标 | 建议初值 |
| --- | --- | --- |
| 结构 | 展示引用的结构有效性 | 100%（硬门禁） |
| 检索 | Evidence Recall@5（Agent 检索并集） | ≥ 0.90 |
| 检索 | Hit@5 / nDCG@5 / MRR@10 | ≥ 0.95 / ≥ 0.80 / ≥ 0.85 |
| 答案 | key-point 覆盖率 / 全要点正确率 | ≥ 0.85 / ≥ 0.75 |
| 忠实性 | context faithfulness | ≥ 0.95 |
| 引用 | 事实性 claim 引用覆盖率 | 100%（硬门禁） |
| 引用 | citation recall / precision | ≥ 0.90 / ≥ 0.95 |
| 拒答 | Refusal accuracy（10 题） | ≥ 0.90（至少 9/10） |
| 拒答 | False refusal（20 题） | ≤ 0.05（至多 1/20） |
| 拒答 | Hallucinated answer rate（10 题） | ≤ 0.05（至多 1/10） |

阈值是建议值，不是文献结论；最终验收跑 2 次基线并做人工复核，阈值与技术方案第 8 节一并冻结。结构有效性、引用覆盖率这类可由规则保证的指标适合做硬门禁；judge 类指标更适合作为软目标和回归告警。最终阈值见 [rag-eval-thresholds.md](research/rag-eval-thresholds.md) 与技术方案第 8 节。

### 3.3 评测集、judge 与人工复核

- 评测集按需求定为 30 题：20 道可回答题、10 道不可回答题（5 道完全无相关内容、5 道有相关内容但不足以支撑回答）。可回答题标注标准答案、`key_points`、依据片段（`doc_id`、原文 `quote`、位置和 required/supporting 等级）；不足题标注 `distractor_evidence`。
- 已在 20 道可回答题中加入 2 道“部分作答”题（问题中一部分有依据、另一部分无依据），用于验收“部分有依据时如何回答”。
- **LLM-as-a-judge 不应是生成模型的自证**：通常建议 judge 与生成模型使用不同厂商/模型家族的模型；本项目因成本约束已决定生成、校验与 judge 均使用 DeepSeek，因此需采用严格 0/1 rubric、独立调用、控制回答顺序与长度影响、固定模型版本与温度、重复关键判定并抽检人工一致率，同时把同源 judge 局限写入报告。
- 30 题规模小：报告每个比例的分子、分母和 Wilson 区间，不把 90% 当作精确能力值；首期人工复核采用“异常题全量复核 + 整体题目分层抽样”，具体方案见第 7 项调研文档及技术方案第 8 节。
- 公开基准（RAGAS、ARES、RGB、CRAG、MultiHop-RAG、RAGBench、RAGChecker、CRUD-RAG 等）可借鉴指标定义、任务切片和人工校准方法，但语料、题目、阈值和 judge 均不能直接迁移。

## 4. 已核实的模型/API 能力约束

- **DeepSeek Chat Completions**：支持 system/user/assistant/tool 消息、function tools、`tool_choice`（`none`/`auto`/`required`/指定函数）、`finish_reason=tool_calls` 和 token 用量字段；当前文档列出的模型 ID 为 `deepseek-flash` 与 `deepseek-v4-pro`。思考模式下不支持 `required` 与指定具体 tool，否则返回 400。
- **DeepSeek Tool Calls**：模型只返回函数调用，客户端执行后以 `role=tool`、`tool_call_id` 回传；`strict` 模式为 Beta，需要 beta base URL；官方文档明确提示 tool arguments 可能不是合法 JSON，调用前必须验证。
- **DeepSeek JSON 模式**：`response_format={"type":"json_object"}` 只保证输出为合法 JSON，仍需提示结构并在本地做 schema 校验。
- **智谱 Embedding-3**：文本 embedding，模型页标注 8K 上下文窗口、向量维度 256–2048；API 文档标注单条 3072 tokens、数组最多 64 条（两处口径不完全一致，按 API 限制处理并截断）。另有独立 rerank API，可作可选增强。
- 上述能力足以支撑“有界工具循环 + 结构化引用 + 服务端校验”；技术方案已固定为 `deepseek-flash`、默认关闭思考模式和启用智谱 rerank，并记录入 Trace。

## 5. 待确认的决策

以下为已确认/采用的决策：

1. **架构（已确认）**：采用有界 Agentic RAG + 混合检索作为首期架构（2026-12-23 确认）。
2. **轮次口径（技术方案采用）**：按实际执行的检索调用计数（最多 3 次）；无效参数不执行；所有工具调用尝试总数最多 5 次，防止空转。
3. **部分作答题（已确认）**：在 20 道可回答题中加入 2 道部分作答类题目，用于验收部分回答能力。
4. **judge / 语义校验模型（已确认）**：利用大模型校验可信度并只综合可信内容输出；本期 Evidence/Claim 校验与离线评测 judge 均使用 DeepSeek `deepseek-flash`。接受同源模型带来的自我偏好风险，通过独立调用、严格 rubric 和人工抽检缓解，并在报告中披露。
5. **rerank（已确认）**：启用智谱 rerank；检索链路为 dense（智谱 Embedding-3）+ BM25 + RRF → rerank。技术方案固定首期起始参数：chunk target 500 / max 800 / overlap 80，候选 20，RRF k=60，top_k=5；参数变更需重跑基线。
6. **DeepSeek 模型与思考模式（已确认）**：生成、校验和 judge 均使用 `deepseek-flash`，默认关闭思考模式；`deepseek-v4-pro` 与思考模式仅作为后续对比配置，变更后需重跑基线。
7. **最终阈值（已确认）**：见 [rag-eval-thresholds.md](research/rag-eval-thresholds.md) 与技术方案第 8 节；接受零容忍硬门禁和其余软目标，最终验收跑 2 次基线。
8. **人工复核（已确认）**：采用“整体题目抽样 + 异常题目全量复核”，仅需求方 1 人复核（基础样本 17/30 + 全部异常题），不做全部 30 题复核；详见技术方案第 8 节。

## 6. 风险与实施提示

- 语义支持校验依赖 LLM/NLI 判官，存在假阳性/假阴性；过度保守会误拒，过度宽松会放过错误引用。需要评测集校准和人工抽检。
- 最多 3 轮检索可能不足以解决所有多跳/多文档问题；需要把 query 规划与一轮多 query 的边界在技术方案中定义清楚，但不能突破硬上限。
- 30 题、10 篇自造文档只适合机制验证和回归，不能代表真实客服场景的泛化效果。
- DeepSeek/智谱外部 API 的版本、限流、成本和稳定性会影响可重复性；模型 ID、提示版本、索引快照必须落痕，密钥只放本地 `.env`。
- 本期不保留文档版本；Trace 快照只保证已引用片段可回看，不等同于知识库恢复能力。

## 7. 参考与详细调研

- 架构详细调研与完整来源：[rag-architecture.md](research/rag-architecture.md)
- 评测详细调研与完整来源：[rag-evaluation.md](research/rag-evaluation.md)
- DeepSeek Chat Completions API：<https://api-docs.deepseek.com/zh-cn/api/create-chat-completion/>
- DeepSeek Tool Calls：<https://api-docs.deepseek.com/zh-cn/guides/tool_calls/>
- 智谱 Embedding-3：<https://docs.bigmodel.cn/cn/guide/models/embedding/embedding-3>
- 智谱文本嵌入 API：<https://docs.bigmodel.cn/api-reference/模型-api/文本嵌入>
- 智谱文本重排序 API：<https://docs.bigmodel.cn/api-reference/模型-api/文本重排序>
- RAG 架构综述：<https://arxiv.org/abs/2312.10997>
- Agentic RAG 综述：<https://arxiv.org/abs/2501.09136>
- RAGAS：<https://arxiv.org/abs/2309.15217>
- RAGChecker：<https://arxiv.org/abs/2408.08067>
- ALCE（带引用生成评测）：<https://arxiv.org/abs/2305.14627>
