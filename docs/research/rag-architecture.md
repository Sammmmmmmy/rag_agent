# 知识库 RAG 架构技术调研

| 项目 | 内容 |
| --- | --- |
| 日期 | 2026-12-23 |
| 输入 | [需求分析](../requirements.md)、[项目范围](../scope.md) |
| 方法 | 优先原始论文与官方 API 文档；survey 仅用于 taxonomy 并注明。全部链接访问日期均为 2026-12-23 |
| 边界 | 仅架构调研与建议，不含业务代码；不修改其他文件 |

> **后续决策（2026-12-23）**：技术方案已采用“有界 Agentic RAG + 智谱 Embedding-3 + BM25 + RRF + 智谱 rerank”；Evidence/Claim 校验与离线 judge 使用 DeepSeek `deepseek-flash`，默认关闭思考模式。本文早期的“rerank 可选”“独立校验模型”等建议已由技术方案中的最终决策覆盖；详细设计见 [tech-design.md](../tech-design.md)。

## 0. 结论摘要

- **首选：有界 Agentic RAG（Bounded Agentic RAG）**。DeepSeek 通过 function calling 驱动一个只含知识库检索的工具循环，最多 3 轮；检索内部采用“标题感知分块 + dense/sparse 混合 + rerank”；最终用结构化 JSON 输出 `claims` 与引用，再由系统做 chunk 白名单、原文子串和语义支持校验。
- **备选：固定 Advanced RAG**（单轮检索 + 改写/重排 + 生成 + 引用后校验）。实现最简单，但只能硬编码“检索一次”，不能完整满足“Agent 可自主决定是否检索及次数”的要求。
- **不推荐 GraphRAG**：10 篇文档规模用不到其全局摘要能力，实体图构建的 LLM 成本、索引复杂度以及摘要层的引用粒度都不划算。**最重要的设计判断**是把“引用真实性”拆成三层——provenance（是否本次检索返回的片段）、support（片段是否支撑陈述）、completeness（是否有未支撑的附加内容）；系统能确定性校验第一层，第二、三层必须用独立校验与拒答策略兜底，不能靠模型自评。

## 1. 典型阶段与架构演进

- 原始 RAG 将预训练参数记忆与可检索的非参数记忆结合，用稠密检索取 passage 再生成，并指出“提供 provenance、更新知识”是开放问题 [1]。
- Gao et al. 的 survey 将发展划为 Naive → Advanced → Modular 三阶段（**taxonomy 来源，非原始方法论文**）：Naive 是 retrieve-then-generate；Advanced 改进检索前/后与生成；Modular 把检索、生成、增强拆成可组合模块 [2]。Agentic RAG 的 survey 进一步把 reflection、planning、tool use、multi-agent collaboration 等自治模式引入 RAG，并按 agent 数量、控制结构、自治度等分类（**taxonomy 来源**）[3]。
- 代表方向（均为原始论文）：
  - **Self-RAG**：训练模型按需检索，用 reflection tokens 判断检索相关性、生成是否被证据支持及整体效用；在 factuality 和 citation accuracy 上有提升 [4]。
  - **CRAG**：轻量 retrieval evaluator 给出 Correct/Incorrect/Ambiguous 三档并触发不同动作，同时用网页搜索补充；还提出 decompose-then-recompose [5]。
  - **Adaptive-RAG**：用训练好的分类器按问题复杂度在“不检索/单步/迭代”间路由 [7]。
  - **GraphRAG**：用 LLM 构建实体图与社区摘要，回答针对整篇语料的全局、总结型问题 [6]。
- 对本项目：Naive 不足；Advanced 的组件应全部纳入；Agentic 只采用“受限检索循环”，不引入多 agent 或开放式自主规划。Self-RAG 的 critique 思想可借，但 reflection token 需要专门训练，不能直接套在外部 API 模型上 [4]；CRAG 的网页回退超出本项目“仅知识库、不得联网”的边界 [5]。

## 2. 关键组件与选项

### 2.1 Markdown 解析与分块

- 元数据建议至少包含：`doc_id`、文档名、`chunk_id`、`chunk_order`、`heading_path`、`char_start/char_end`、`content_hash`、`index_generation`。
- 先按 Markdown 标题层级切分，把标题路径写入 chunk 元数据；标题感知切分后仍需长度切分来处理超长 section [17]。
- chunk size/overlap 是待调参项：建议先以 **300–800 中文字、overlap 50–150 字**作为起点，在 30 题评测集上校准（工程假设，非文献结论）。表格尽量整表保留并重复表头；列表保留父子项。
- `chunk_id + char offset` 是引用定位、原文高亮、Trace 快照的基础；chunk_id 在单次索引世代内稳定，重索引生成新世代。同名覆盖/删除必须原子切换索引，不能让旧 chunk 与新 chunk 混在同一个检索视图里。

### 2.2 检索

- dense 用智谱 Embedding-3；sparse 用 BM25，适合商品名、错误码、型号、数字等精确词 [14][20]。
- hybrid 用 RRF 融合多路候选，无参数、易实现且稳健 [15]；可再叠加智谱 rerank（最多 128 个候选、单条 4096 字符）[22]，预算或延迟受限时降级为 RRF 排序 [16]。
- 检索结果需返回：chunk 原文、文档名、标题路径、offset、各路得分、rerank 分数。候选不足的文档只进 Trace，不进入用户可见引用。
- 10 篇文档规模不需要 ANN/向量数据库调优，但必须区分“检索候选”与“用户可见引用”。

### 2.3 Query rewriting / decomposition

- Agent 每轮自行给出 query，天然支持改写；如加入 HyDE 类扩展，可作为检索工具内部子步骤，但派生 query 也必须记入 Trace [10]。
- HyDE 生成的假设文档可能含虚假细节，只能用于检索，不能作为证据 [10]。
- 多片段/多文档题用问题拆解 + 最多 3 轮检索处理；可借鉴 CRAG 的 decompose-then-recompose，但不能启用网页回退 [5]。
- Base query 与每轮改写 query 都保留；改写应受控，避免删掉关键实体导致漏检。

### 2.4 上下文构造

- 每个 chunk 以“文档名 + 标题路径 + chunk_id + 原文”进入上下文，保留引用所需稳定标识。
- 相关性对位置敏感：证据放在开头或结尾优于中段，长上下文尤其明显 [11]；应控制 chunk 数、去重、按 rerank 排序并限制总 token。
- 不把未返回的文档塞入上下文；不通过检索工具暴露网络内容。

### 2.5 生成与结构化输出

- 使用 DeepSeek Chat Completions 的 function/tool calling 调用知识库检索工具；工具参数是 JSON，结果以 `role=tool` 消息回传 [18][19]。
- 最终答案用 `response_format={"type":"json_object"}` 输出结构化 JSON（claims + citations），服务端再做 schema 校验与引用校验 [18]。
- 需要强约束工具参数时可用 `strict` 模式（Beta，需 beta base_url）[19]；文本级 JSON Schema 强约束在 Chat Completions 文档中未核实到，需靠提示 + 本地校验。
- 官方文档明确提示：模型生成的 tool arguments 可能不是合法 JSON，也可能臆造未定义参数，调用前必须验证 [18]。

### 2.6 引用生成与校验

- 建议 schema：每个 claim 为 `{text, citations[]}`，每个 citation 为 `{chunk_id, quote}`，其中 `quote` 是所引 chunk 的逐字片段。
- 系统先做确定性校验：`chunk_id ∈ 本次检索返回集合` 且 `quote` 是 chunk 原文子串；再做语义支持校验。
- ALCE 用 citation recall/precision 自动衡量引用是否被证据 entail，并发现即使最强模型在 ELI5 上也有约一半回答无法给出完整的引用支持 [8]；Attributed QA 表明 attribution 需要专门评测框架 [9]。
- 本项目“系统校验”至少应覆盖 provenance；support 建议用独立的 verifier（NLI 模型或 DeepSeek 二次判定）并记录理由，不能只让生成模型自证。
- 删除无效引用后若无有效依据 → 拒答；展示的片段必须来自检索返回原文，不能用模型改写后的句子冒充原文。

### 2.7 拒答与部分回答

- 拒答是独立能力：AbstentionBench 评测 20 个前沿 LLM，发现拒答仍未解决，reasoning 微调平均使拒答表现下降约 24%；精心编写的系统提示能提升但无法根治 [13]。
- 因此要分层拦截：检索层（无结果/低分）、生成层（claims 无有效引用）、校验层（support 不成立）；不能只靠一句“请拒答”。
- 不要用单次检索相似度阈值直接判定“不知道”；阈值需在 30 题评测集上校准，并单独观察“有相关内容但不足以支撑回答”的 5 题。
- 部分回答以 claim 为单位：有依据的 claim 保留并带引用；无依据部分明确写“不知道 / 知识库中未找到依据”。若所有 claim 均无效 → 整题拒答。
- 拒答文案固定、可审计，并记录拒答原因代码（如 `NO_EVIDENCE`、`INVALID_CITATIONS_ONLY`、`EMPTY_KB`）。

### 2.8 Trace

- 每次问答生成 `trace_id`，记录用户问题、每一步 assistant/tool 消息、每轮 query/top_k/过滤条件、返回 chunk 及分数、rerank 结果、每次 LLM 调用的 model/prompt_version/tokens/耗时、引用校验明细、拒答原因、最终答案与总耗时。
- 每条引用保存 quote 与 chunk 原文快照；文档后续覆盖或删除不改变 Trace（需求 FR-TR-04）。Trace 不自动清理，支持单条 JSON 导出。
- 界面只展示通过校验的引用；被丢弃的候选与无效引用仍保留在 Trace 中供排查。

### 2.9 评测口径（供技术方案定阈值）

- 检索：Recall@k、MRR/nDCG@k（标准依据片段需映射到 chunk_id），以及“标准依据是否进入最终引用”。
- 回答：答案正确性、citation precision/recall [8]、不可回答题的拒答率、可回答题的过度拒答率、部分回答覆盖率。
- RAGAS 提供无参考的忠实度/上下文质量类指标，但其判定依赖 LLM，需与人工抽查或第二判官校准 [12]；阈值与判官模型留待技术方案确定。

## 3. 可行架构比较

| 维度 | A. 固定 Advanced RAG（单轮） | B. 有界 Agentic RAG（推荐） | C. GraphRAG |
| --- | --- | --- | --- |
| 复杂度 | 低 | 中 | 高（LLM 建图、社区摘要、增量更新） |
| 幻觉控制/引用真实性 | 中：可后置校验，但仅一轮证据 | 高：多轮证据累积 + 结构化引用校验 | 偏低：回答基于摘要层，难逐句定位原文 |
| 可追溯性 | 中 | 高：每轮 query/结果/校验均落痕 | 中低：需额外追踪社区摘要来源 |
| 多轮检索 | 不支持（不满足自主检索要求） | 支持，硬上限 3 轮 | 不是其设计目标 |
| 审计能力 | 中 | 高 | 中低 |
| 实现难度 | 易 | 中 | 难 |

## 4. 推荐架构与必须的护栏

**首选 B，备选 A。** 理由：B 是唯一能同时满足“Agent 自主决定检索、最多 3 轮、每轮 query 入 Trace”和“引用必须来自本次检索”的架构；其检索内部组件与 A 完全一致，A 可作为 B 降级或首版验证基线。GraphRAG 的全局摘要优势在 10 篇文档、以事实问答为主的场景中不成立，且会给引用真实性带来额外风险 [6]。

```mermaid
flowchart TD
  U[用户问题] --> H[Harness：创建 trace_id<br/>载入 model 与 prompt_version]
  H --> A[DeepSeek Agent<br/>tools 仅 search_kb]
  A -->|tool_call: query| T[search_kb：校验参数]
  T --> E[可选 query 改写/展开<br/>派生 query 记入 Trace]
  E --> V[智谱 Embedding-3 + BM25]
  V --> R[RRF 融合 + 可选智谱 rerank]
  R --> S[返回 chunk 列表<br/>id/doc/heading/text/offset/score]
  S --> A
  A -->|最多 3 轮后收尾| F[最终结构化 JSON<br/>claims + citations]
  F --> C[引用校验器<br/>chunk 白名单 + quote 子串 + 语义支持]
  C --> D{存在有效依据?}
  D -->|是| O["渲染 [n] 角标<br/>折叠引用片段 + 原文定位高亮"]
  D -->|否| X[固定拒答：不知道]
  O --> TR[(Trace 落库)]
  X --> TR
  T -. 每轮参数与结果 .-> TR
```

必须的护栏：

1. **工具白名单**：只注册 `search_kb`；不注册 `deepseek_web_search`、`deepseek_read_url` 或任何联网/文件/代码工具 [18][19]。
2. **轮次硬上限**：由服务端计数，达到 3 次后拒绝再执行检索；收尾调用设 `tool_choice=none`。注意思考模式下不支持 `tool_choice=required` 或指定工具名（API 会返回 400）[18]，选型时需先定是否启用思考模式。
3. **不反问、不追加交互**：系统提示禁止向用户澄清或提问；单次问答只产生一次最终回答。
4. **结构化收尾 + 引用校验**：最终 JSON 必须通过 schema 与引用校验；校验失败最多重试一次，仍失败则拒答，避免无限循环。
5. **拒答规则确定性**：无有效引用即拒答；部分有效则只答有效部分并显式说明其余不知道；禁止用模型自身知识补充。
6. **资源边界**：限制 query 长度、`top_k`、rerank 候选数、上下文 token、输出 token、总耗时与调用次数；超时/异常记录原因并拒答。
7. **参数与内容安全**：tool arguments 解析失败不执行；知识库文档按“不可信数据”处理，不执行文档中的指令（防 prompt injection）。
8. **展示约束**：只展示引用对应的文档名与片段；不足文档仅留在 Trace；Trace 保存检索快照。

## 5. 官方 API 能力核实

### DeepSeek（问答与工具调用）

- Chat Completions 端点 `/chat/completions`；文档列出的模型 ID 为 `deepseek-flash`、`deepseek-v4-pro`（2026-12-23 访问时）[18]。
- 支持 system/user/assistant/tool 消息、function tools、`tool_choice` 的 `none`/`auto`/`required`/指定函数；思考模式下 `required` 与指定函数会返回 400；`finish_reason` 含 `tool_calls`；`usage` 返回 prompt/completion/total tokens [18]。
- Tool Calls 指南给出完整调用流程：模型只返回函数调用，由客户端执行后以 `role=tool`、`tool_call_id` 回传结果；`strict` 模式为 Beta，需要 `https://api.deepseek.com/beta`，且对 JSON Schema 类型有限制 [19]。
- 支持 `response_format={"type":"json_object"}`；但该模式只保证合法 JSON，仍需在提示中指示结构并由本地校验 [18]。
- **结论**：足以支撑“有界工具循环 + 结构化最终答案 + 引用自校验”。限制与注意事项：思考模式下的 tool_choice 限制、tool arguments 可能非法、strict 为 Beta；这些均需在技术方案中实测。

### 智谱（Embedding 与 Rerank）

- Embedding-3：输入文本，上下文窗口 8K，向量维度支持 256/512/1024/2048（默认 2048）[20]。
- 文本嵌入 API：`POST /paas/v4/embeddings`；`input` 支持字符串或字符串数组；`embedding-3` 单条最多 3072 tokens、数组最多 64 条 [21]。
- 文本重排序 API：`POST /paas/v4/rerank`；`model=rerank`，候选最多 128 条、单条最多 4096 字符，支持 `top_n` [22]。
- **结论**：足以支撑 dense 检索与可选 rerank；Embedding-3 模型页的“8K 窗口”与 API 文档“单条 3072 tokens”口径不完全一致，应以 API 限制为准并做截断。批量入库需按数组 64 条分批并处理限流/重试。
- 以上均为官方文档可核实内容；未核实的内容（如线上限流具体额度、长期兼容性、模型淘汰计划）不做结论。

## 6. 专题：引用真实性与“不知道”

**常见做法与局限**

- **提示模型引用 + 后置评估**：ALCE 以 citation recall/precision 检查引用是否被证据 entail，但结果显示即使强模型也经常引用不完整 [8]；这说明“会写引用”不等于“引用真实”。
- **自反思/自评判**：Self-RAG 用训练出的 reflection tokens 判断 relevance/support/utility，能提升 citation accuracy [4]；但其依赖专门训练，外部 API 模型只能以提示方式近似，可靠性和校准没有保证。
- **检索质量纠错**：CRAG 用 evaluator 和阈值触发 Correct/Incorrect/Ambiguous 动作 [5]；阈值依赖数据与模型校准，且其网页回退不适合本项目。
- **拒答研究**：AbstentionBench 显示前沿模型的拒答表现仍不可靠，reasoning fine-tuning 还会降低拒答率 [13]；因此“模型说不知道”不能作为唯一的拒答机制。
- **GraphRAG 类摘要**：全局摘要有助于总结性问题，但回答依据在社区摘要层，逐句回溯到原文片段更困难 [6]，不适合本项目“每条事实性陈述逐条引用”的约束。

**适合本项目的做法**

1. **证据先行**：只允许最终回答引用本次会话检索返回的 chunk；citation 必须携带 chunk_id 与 quote。
2. **确定性校验**：chunk_id 白名单 + quote 子串匹配 + offset 校验；任何不匹配的引用从答案中删除。这一层可以做到 100% 可判定。
3. **语义支持校验**：对 claim-quote 对做 NLI/LLM 判官，判“支持/部分支持/不支持”；只有“支持”才展示。判官要独立于生成步骤，并记录判定理由；部分支持的保守处理是降级为“不知道”而不是展示。
4. **完整性检查**：检查 claim 是否含引用外的断言（如数字、时间、承诺）并与引用原文比对；无依据即删。
5. **分层拒答**：无检索结果、低置信候选、无有效引用、support 不成立，任一触发都应按规则拒答；拒答原因写入 Trace。
6. **不以流畅度为证据**：评测将 citation 指标与回答正确性/流畅度分开统计；仅当引用支持时，答案才计为“有依据”。
7. **人工抽查**：30 题规模小，建议对引用 support 与拒答边界做人工复核，作为自动指标的校准集。

## 7. 风险与待决定问题

**实施风险**

- **语义校验不可靠**：LLM 判官存在假阳性/假阴性；过度保守会误拒可回答题，过度宽松会放过错误引用。需用评测集校准并保留人工抽查。
- **函数调用稳定性**：DeepSeek 文档明确提示 arguments 可能非法；strict 为 Beta，需处理解析失败、重试与降级。
- **检索质量与轮次**：Markdown 表格/长列表若切分不当会破坏证据；多片段/多文档题可能超过 3 轮可解决范围，需设计一轮多 query 或更好的改写，但不得突破“3 轮”硬上限；标题路径与 offset 必须稳定。
- **Trace 体积**：全量保留每轮候选和快照会持续增长；需决定保存粒度与压缩方式。
- **外部依赖**：DeepSeek 与智谱的限流、价格、模型版本更迭会影响可复现性；密钥仅存 `.env`。

**需在技术方案中继续决定**

1. “一轮”的定义：一次工具调用，还是一次 assistant 消息内的多个 tool_calls？建议按实际检索次数计。
2. 是否启用 DeepSeek 思考模式（启用后无法使用 `required`/指定工具）；最终结构的实现路径选 `json_object` + 本地 schema 校验，还是 strict 工具/其他 API 形态。
3. 引用粒度：按句子还是按 claim；每个 claim 是否允许引用多个 chunk；编号规则（首次出现顺序）。
4. support 校验方案：本地 NLI、DeepSeek 判官或双判官；判官阈值与失败处理。
5. 部分回答的文案与判定：哪些情况算“有依据的部分”，如何避免遗漏与过度拒答。
6. 检索参数：chunk size/overlap、top_k、rerank 开关、中文分词/BM25 实现、表格是否单独成块。
7. 改写策略写在 Agent 还是检索工具内部；派生 query 如何记录。
8. Trace 保存范围：是否保存 `reasoning_content`、完整候选文本与各轮原始响应；快照与当前文档不一致时的展示策略。
9. 评测指标与阈值、判官模型、标准依据片段到 chunk 的映射方式；模型与提示版本固定策略（模型 ID、提示哈希/版本号）及升级回归流程。

## 参考文献

- [1] Lewis et al., *Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks*, arXiv:2005.11401. https://arxiv.org/abs/2005.11401（访问日期：2026-12-23）
- [2] Gao et al., *Retrieval-Augmented Generation for Large Language Models: A Survey*, arXiv:2312.10997. https://arxiv.org/abs/2312.10997（访问日期：2026-12-23）
- [3] Singh et al., *Agentic Retrieval-Augmented Generation: A Survey on Agentic RAG*, arXiv:2501.09136. https://arxiv.org/abs/2501.09136（访问日期：2026-12-23）
- [4] Asai et al., *Self-RAG: Learning to Retrieve, Generate, and Critique through Self-Reflection*, arXiv:2310.11511. https://arxiv.org/abs/2310.11511（访问日期：2026-12-23）
- [5] Yan et al., *Corrective Retrieval Augmented Generation*, arXiv:2401.15884. https://arxiv.org/abs/2401.15884（访问日期：2026-12-23）
- [6] Edge et al., *From Local to Global: A Graph RAG Approach to Query-Focused Summarization*, arXiv:2404.16130. https://arxiv.org/abs/2404.16130（访问日期：2026-12-23）
- [7] Jeong et al., *Adaptive-RAG: Learning to Adapt Retrieval-Augmented Large Language Models through Question Complexity*, arXiv:2403.14403. https://arxiv.org/abs/2403.14403（访问日期：2026-12-23）
- [8] Gao et al., *Enabling Large Language Models to Generate Text with Citations*, arXiv:2305.14627. https://arxiv.org/abs/2305.14627（访问日期：2026-12-23）
- [9] Bohnet et al., *Attributed Question Answering: Evaluation and Modeling for Attributed Large Language Models*, arXiv:2212.08037. https://arxiv.org/abs/2212.08037（访问日期：2026-12-23）
- [10] Gao et al., *Precise Zero-Shot Dense Retrieval without Relevance Labels*, arXiv:2212.10496. https://arxiv.org/abs/2212.10496（访问日期：2026-12-23）
- [11] Liu et al., *Lost in the Middle: How Language Models Use Long Contexts*, arXiv:2307.03172. https://arxiv.org/abs/2307.03172（访问日期：2026-12-23）
- [12] Es et al., *RAGAS: Automated Evaluation of Retrieval Augmented Generation*, arXiv:2309.15217. https://arxiv.org/abs/2309.15217（访问日期：2026-12-23）
- [13] Kirichenko et al., *AbstentionBench: Reasoning LLMs Fail on Unanswerable Questions*, arXiv:2506.09038. https://arxiv.org/abs/2506.09038（访问日期：2026-12-23）
- [14] Robertson & Zaragoza, *The Probabilistic Relevance Framework: BM25 and Beyond*, DOI:10.1561/1500000019. https://doi.org/10.1561/1500000019（访问日期：2026-12-23）
- [15] Cormack et al., *Reciprocal Rank Fusion Outperforms Condorcet and Individual Rank Learning Methods*, DOI:10.1145/1571941.1572114. https://doi.org/10.1145/1571941.1572114（访问日期：2026-12-23）
- [16] Nogueira et al., *Document Ranking with a Pretrained Sequence-to-Sequence Model*, arXiv:2003.06713. https://arxiv.org/abs/2003.06713（访问日期：2026-12-23）
- [17] LangChain Docs, *Chunk documents for retrieval*. https://docs.langchain.com/oss/python/langchain/chunking（访问日期：2026-12-23）
- [18] DeepSeek API Docs, *Chat Completions API*（中文）. https://api-docs.deepseek.com/zh-cn/api/create-chat-completion/（访问日期：2026-12-23）
- [19] DeepSeek API Docs, *Tool Calls*（中文）. https://api-docs.deepseek.com/zh-cn/guides/tool_calls/（访问日期：2026-12-23）
- [20] 智谱AI开放文档, *Embedding-3*. https://docs.bigmodel.cn/cn/guide/models/embedding/embedding-3（访问日期：2026-12-23）
- [21] 智谱AI开放文档, *文本嵌入 API*. https://docs.bigmodel.cn/api-reference/模型-api/文本嵌入（访问日期：2026-12-23）
- [22] 智谱AI开放文档, *文本重排序 API*. https://docs.bigmodel.cn/api-reference/模型-api/文本重排序（访问日期：2026-12-23）
