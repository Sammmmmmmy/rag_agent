# Rerank 优化研究：本地 RAG Demo（研究笔记）

| 项目 | 内容 |
| --- | --- |
| 日期 | 2026-12-23 |
| 状态 | 研究建议稿已进入 P0 实现与验证；P0 新基线因 U07 拒答硬门禁失败，未验收 |
| 范围 | 10 篇自造 Markdown、41 个 chunk；30 题评测集，其中 20 道可回答（18 完整 + 2 部分） |
| 当前检索 | Zhipu `embedding-3` dense top-20 + jieba BM25 top-20 → RRF(k=60) top-20 → Zhipu `rerank` → final top-5 |
| 输入 | [retrieval.py](../../backend/app/services/retrieval.py)、[clients.py](../../backend/app/services/clients.py)、[chunking.py](../../backend/app/services/chunking.py)、[config.py](../../backend/app/config.py)、[report.json](../../artifacts/eval-baseline/results/20261223T093245Z/report.json)、[retrieval_research.json](../../data/runtime/retrieval_research.json)、[retrieval_research2.json](../../data/runtime/retrieval_research2.json)、[rag_eval_set.yaml](../../data/eval/rag_eval_set.yaml) |

> **实现结果更新（2026-12-23）**：P0 已实现（commit `a8a3446`）：`return_raw_scores=true`、请求全部 RRF 候选分数、按 `(-score, rrf_rank)` tie-break。离线 direct A/B 为 Hit@5 20/20、MRR@5 1.000、nDCG@5 0.994，Q01/Q15 恢复；但 30 题 × 2 轮自动基线因 U07“会员是否包含延保”被回答并引用 distractor 片段，触发「不足文档零展示」硬门禁（1/5，两次），`baseline_passed=false`。该结果未通过原零容忍硬门禁；产品方已按 MVP 条件验收接受 U07 1/5 为已知限制，详见 [MVP 验收记录](../../artifacts/eval-baseline/results/20261223T102133Z/MVP-ACCEPTANCE.md)。旧基线仍是历史零容忍通过版本。下一步需要窄范围拒答修复：命中只列相邻权益、未明确说明被问事项时，不能用“未提及”作答；Final Auditor 对应判不足。详见 [P0 归档结果](../../artifacts/eval-baseline/results/20261223T102133Z/README.md)。
>
> **结论先行**：当前 direct-retrieval 的 2 题损失（Q01、Q15）不是 RRF 召回失败，也不是 required chunk 在重排模型下语义明显更差；最直接的证据是 required chunk 的 rerank 分数被归一化到 1.0，与大量候选并列，排序被 tie 顺序决定。官方 `/rerank` 提供 `return_raw_scores`；本笔记的临时探针显示，启用原始分数后，同一 20 道题上 Hit@5 20/20、MRR@5 1.0、nDCG@5 0.9939。该结果属于同一评测集上的 in-sample 诊断，不是已验证的基线。首要建议是**先用原始分数解决分数分辨率/并列问题，并保留 RRF 作为确定性 tie-break；不要先换模型、改 chunk 表示或扩大候选深度。**
>
> **模型名核验**：官方 `/paas/v4/rerank` 的 OpenAPI 中 `model` 枚举只有 `rerank`；`GLM-rerank` / `GLM-rerank-pro` 出现在托管知识库的计费和 FAQ 中，没有找到它们作为独立 `/rerank` 模型参数的官方说明。本仓库用 `rerank-pro` 调 `/rerank` 无可用结果，与“模型名不在该端点支持范围”一致；不能据此判断模型强弱。详见 [1][2][3]。

## 0. 结论摘要

1. **RRF 候选池不是瓶颈。** 诊断显示 required evidence 在 RRF top-20 中覆盖 25/25；RRF-only top-5 为 Hit 20/20、MRR 0.975、nDCG 0.974。当前 rerank top-5 为 Hit 18/20、MRR 0.575、nDCG 0.659。
2. **当前重排的主要问题是分数饱和/并列。** 100 个 rerank top-5 分数中 51 个恰好为 1.0，最小约 0.99999356。Q01、Q15 的 required chunk 在 RRF 中均为第 1 名，但 rerank 分数同样是 1.0，最终被排到约第 5/7 名；当前实现又只向 API 请求 `top_n=5`，并列项的截断/排序进一步依赖 API 返回顺序。
3. **官方 API 提供 `return_raw_scores`。** 官方文档说明该字段默认 `FALSE`，可返回原始分数 [1]。本笔记临时探针对 Q01/Q15 观测到：默认分数为 1.0 的 required chunk，原始分数分别为 26.28125、22.671875，均为该查询第 1 名。
4. **临时探针结果（in-sample）。** 对 20 道可回答题，使用原始分数、RRF top-20 候选、本地取 top-5：Hit 20/20、MRR 1.0、nDCG 0.9939；只重排 RRF top-5 也得同样结果。该探针未写入代码，也未污染基线产物；但其结果仍需按第 6 节做正式 A/B 和端到端复跑。
5. **建议优先级。** P0：请求原始分数 + 请求完整候选分数（不依赖 API 的 top-5 并列顺序）+ 以 RRF rank 作确定性 tie-break；保留 top-20 候选和 top-5 输出。P1：若原始分数因外部原因不可用，再比较“完整候选分数 + RRF tie-break”或经过预先登记的 RRF+rerank 融合。P2：候选深度、查询分解、标题/表格表示、替代模型均暂不优先。
6. **阈值不能为这次改动而调。** 现有软目标 Hit ≥19/20、nDCG ≥0.80、MRR ≥0.85 保持不变；硬门禁必须保持通过。20 题样本小，应报告计数、分母和 Wilson 区间，不把 20/20 说成“统计保证”。

## 1. 当前实现核验

### 1.1 检索链路

配置默认值见 [config.py](../../backend/app/config.py) 与 [.env.example](../../.env.example)：`retrieval_candidates=20`、`retrieval_top_k=5`、`rrf_k=60`、`rerank_enabled=true`、`zhipu_rerank_model="rerank"`、`zhipu_embedding_model="embedding-3"`。

1. **Dense**：`_dense_ranks` 用 `embedding-3` 生成 query 向量，与已归一化的 chunk 向量点积；按分数降序、稳定排序，只保留 `score > 0` 的最多 20 个候选。见 [retrieval.py](../../backend/app/services/retrieval.py) 的 `_dense_ranks`。
2. **BM25**：`_bm25_ranks` 用 `jieba.cut_for_search` 分词，`BM25Okapi` 打分；同样只保留正分的最多 20 个候选。见 [retrieval.py](../../backend/app/services/retrieval.py) 的 `_bm25_ranks` 与 [chunking.py](../../backend/app/services/chunking.py) 的 `tokenize_for_bm25`。
3. **RRF**：dense 和 BM25 各按名次累加 `1 / (60 + rank)`，再按 RRF 分数降序、原始索引升序取前 20。RRF 完全不使用 dense/BM25 的原始分数，只使用名次。
4. **Rerank**：对 RRF top-20 的每个 chunk 构造 `embedding_text`，调用 Zhipu `/rerank`，`top_n=5`；客户端解析 `results`（缺失时兼容 `data`），按 `relevance_score`（缺失时 `score`）降序，截取 top-5。见 [clients.py](../../backend/app/services/clients.py) 的 `ZhipuRerankClient.rerank`。
5. **输入文本**：`embedding_text = "\n".join(heading_path + [content])`。因此 rerank 输入包含 H1/H2 等 heading path 和正文，但**不包含 `doc_name` / 文件名**；dense 和 BM25 也使用同一个 `embedding_text`。见 [chunking.py](../../backend/app/services/chunking.py) 的 `build_embedding_text`。
6. **表格**：`chunk_markdown` 把全表视为 atomic block，表格行不会被拆散；Q01 所在 chunk 实际包含表头、全部数据行和后续说明文字。全库 41 个 chunk 中有 3 个含 Markdown 表格。

### 1.2 回退行为与边界

- `rerank_enabled=false`：直接取 RRF top-5，`rerank_error` 为空。
- rerank 调用抛异常、返回空结果、或所有返回项都无效：回退到 RRF top-5，并记录 `rerank_error`。
- rerank 返回部分有效项：`selected` 非空，**不会**用 RRF 结果补齐到 5 条；最终可能少于 top-5。
- API 返回的索引越界、重复或非整数会被跳过；只要存在有效项，就不触发回退。
- 客户端 `_post` 对网络/5xx/429 重试一次；4xx（429 除外）立即失败。失败后由 retrieval 层回退。
- `rerank_error` 会进入 `SearchResult` 和 Agent 的 tool result/trace，便于定位，但不会自动切换模型或关闭 rerank。
- 由于当前请求 `top_n=5`，API 在大量同分候选中只返回 5 条；应用层拿不到第 6–20 名的分数，无法在本地重新按 RRF 或其他规则处理并列。

### 1.3 评测口径

- `direct_retrieval_metrics` 在 [metrics.py](../../backend/app/evaluation/metrics.py) 中用 top-5 计算 Hit@5、MRR、nDCG@5；MRR 的“first required chunk”只看 top-5。
- 报告字段原名 `mrr_at_10`，但实际按 top-5 计算（报告自身也有注释说明）。本项目已单独修正为 `mrr_at_5`；本笔记其余历史数值沿用当时的字段命名。该修正与 rerank 优化分开提交。
- `direct_retrieval` 使用**原始问题**，不经过 Agent 改写；Agent 并集检索另算 `evidence_recall_agent_union`。两者不能混比。

## 2. 本地诊断：观测事实

以下数字均来自 2026-12-23 的同一个 eval DB（41 chunks、10 docs）和同一 20 道可回答题。

| 方案 | Hit@5 | MRR@5 | nDCG@5 | 说明 |
| --- | --- | --- | --- | --- |
| 当前生产 rerank（RRF top-20 内取 top-5） | 18/20 | 0.575 | 0.659 | Q01、Q15 未命中 |
| RRF-only top-5 | 20/20 | 0.975 | 0.974 | required 在 RRF top-20 覆盖 25/25 |
| 只在 RRF top-5 内重排（默认分数） | 20/20 | 0.804 | 0.856 | 保住 recall，但顺序变差 |
| 重排 RRF top-20（默认分数） | 19/20 | 0.763 | 0.806 | Q15 未命中 |
| 重排全部 41 个（默认分数） | 19/20 | 0.677 | 0.752 | 候选更多未带来收益 |
| RRF+rerank 默认分数融合（w=0.1–0.75） | 20/20 | 1.0 | 0.992 | 探索性、in-sample |
| 原始分数重排（本次临时探针） | 20/20 | 1.0 | 0.9939 | RRF top-20 或 top-5 均同值；见 2.2 |

### 2.1 分数饱和与并列

- 100 个 rerank top-5 分数中，51 个严格等于 1.0，最小值约 0.99999356。
- Q01 的 required chunk（`0a2f...:0001`，吸力参数表）在 RRF 排名第 1，rerank 分数 1.0，但在诊断的全量重排中排到第 5；Q15 的 required chunk（`f3de...:0002`，Wi-Fi 要求）在 RRF 排名第 1，rerank 分数 1.0，排到第 7。当前生产只请求 `top_n=5`，因此这类并列 chunk 是否进入最终 5 条，会被 API 的并列返回顺序决定；这与当前生产错过 Q01/Q15 的现象一致。
- 用默认分数把候选限制在 RRF top-5 内，Hit 仍为 20/20，但 MRR 降到 0.804；这说明即使召回没丢，默认分数的并列也破坏了“让 required chunk 留在第 1 位”的排序。

### 2.2 原始分数临时探针

官方 `/rerank` 请求支持 `return_raw_scores`，默认 `FALSE`；本仓库客户端当前没有传这个字段 [1]。

本笔记在**不修改任何仓库文件**的前提下，对 20 道可回答题额外调用 `/rerank`：

- 请求参数：`model=rerank`、`query=原始问题`、`documents=41 个 chunk 的 embedding_text`、`top_n=41`；分别以默认分数和 `return_raw_scores=true` 各调用一次。
- 之后在内存中按 RRF top-20 取候选、按分数取 top-5，复用 `direct_retrieval_metrics` 计算指标；没有写入代码或基线产物。
- 结果：原始分数方案 Hit@5 20/20、MRR 1.0、nDCG@5 0.9939；只用 RRF top-5 候选也得到同样结果。默认分数方案在同一探针中为 Hit 19/20、MRR 0.763、nDCG 0.806（与既有诊断一致）。
- Q01 required chunk 的默认分数 1.0、原始分数 26.28125，原始排名第 1；Q15 required chunk 的默认分数 1.0、原始分数 22.671875，原始排名第 1。
- 观察到的默认分数与原始分数关系与“默认做归一化/压缩到 0–1、原始值保留更多区分度”一致，但官方文档只承诺“返回原始分数”，没有定义具体变换；本笔记不把 sigmoid/logit 当作官方事实。

**证据等级**：这是同一评测集、同一 DB、同一批问题上的一次性 in-sample 探针，不是版本化基线，也没有做跨查询/跨语料验证。它足以支持“先验证原始分数”这一优先级，但不足以直接宣布上线。

## 3. 原因判断：观测事实与假设

| 判断 | 类型 | 依据 | 影响 |
| --- | --- | --- | --- |
| required 证据已在 RRF top-20 中，RRF top-5 本身 20/20 | **观测事实** | 诊断覆盖 25/25；RRF-only 20/20 | 候选深度不是当前首要瓶颈；加大深度不会解决排序损失 |
| 默认 rerank 分数饱和、并列严重 | **观测事实** | 51/100 为 1.0；min≈0.99999356；Q01/Q15 分数 1.0 却排 5/7 | 分数不能区分 required 与近似候选，排序受 tie 顺序影响 |
| 原始分数恢复了区分度，并修复 Q01/Q15 | **观测事实（in-sample）** | 临时探针 Q01/Q15 原始排名均第 1；20/20、MRR 1.0 | 最值得先做的低风险修复是切换分数输出/请求更多分数 |
| 只把 rerank 限制在 RRF top-5 不能提升 Recall | **事实** | 限制在 top-5 只改变 5 条内的顺序；若 required 在 RRF 第 6–20，仍不可见 | 它是 recall-preserving，但不是 recall-improving；对当前语料足够，泛化上不如保留 top-20 |
| 重排全部 41 个无收益 | **观测事实** | 默认 all41 19/20；原始 all41 与 top20 同值 20/20 | 在 41 个 chunk 的小语料中，扩大候选只会增加干扰/成本 |
| 重排模型是“通用模型、不了解本语料”导致失败 | **假设（当前证据不支持为主因）** | 原始分数下 required chunk 全部可排到第 1（MRR 1.0），说明语义排序本身在这个语料上没有系统性失败 | 若换模型，可能解决不了“分数分辨率”问题；换模型应作为后续独立实验 |
| 表格 Markdown 表示导致 Q01 失败 | **假设（当前证据不支持）** | Q01 所在 chunk 包含表头和完整表格；原始分数下该 chunk 排第 1 | 表格转 prose 不应先于原始分数尝试 |
| 多意图问题导致 reranker 把 required 推后 | **假设（非当前主因）** | Q01 是多子问题，但原始分数下 required 排第 1；Agent 最多 3 轮改写，并集召回 30/30 | 查询分解已有 Agent 侧实现；直接指标按设计不使用改写，不应为了指标去改语义 |
| 去掉 doc title 是主要问题 | **假设（当前证据不支持）** | heading_path 已包含 H1/H2；缺失的是文件名 `doc_name`，而当前 demo 文件名本身不含语义（如 `01-product-overview.md`） | 加文件名收益预计很小；若要加“上下文卡片”，需重索引并单独验证 |
| 小语料导致 rerank 不稳 | **部分支持** | 41 个 chunk、RRF top-5 已接近完美，rerank 可改善空间本来就小；top-20 占语料近一半 | 这说明“不要为小语料加复杂度”，不等于 rerank 永久无效 |

**关于 Q01/Q15 的精确机制**：可以确认的是“required 分数为 1.0 且最终排名靠后”；可以确认当前请求只取 `top_n=5`；因此“并列截断/返回顺序”是合理且证据充分的解释。没有直接抓取生产请求的完整 20 个候选分数，无法把“API 截断”与“应用层排序”对每一条的贡献完全拆开，这一点应保留为待验证项。原始分数探针直接验证了“分数分辨率”这条路径。

## 4. 外部研究与官方文档证据

以下只使用官方文档、原始论文/作者页面或厂商官方工程报告；厂商基准不是独立第三方基准，均单独标注。

### 4.1 智谱 rerank API 与模型名

- 官方 `POST /paas/v4/rerank` 的请求 body：`model` 的 enum 只有 `rerank`；`query` 最大 4096 字符；`documents` 最多 128 条、单条最大 4096 字符；`top_n` 默认 0 返回全部；`return_raw_scores` 默认 `FALSE`，可返回原始分数 [1]。
- 官方 API 定价页把 `Rerank` 列为“重排序模型”，上下文 4K；知识库服务中另列 `GLM-rerank-pro` 为多模态重排序 [13]。
- 官方知识库计费页列出 `GLM-rerank-pro`、`GLM-rerank`、`bge-reranker-large` 作为托管知识库的“开启重排”选项 [2]；知识库 FAQ 提到 `rerank_status: 1`、查询重写、扩召、上下文增强等知识库级能力 [3]。
- **核验结论**：独立 `/rerank` 端点文档只支持 `rerank`；`rerank-pro`/`GLM-rerank-pro` 属于托管知识库语境。未找到“把 `rerank-pro` 传给 `/rerank` 可用”的官方说明，因此不能确认存在该别名。本仓库的 `rerank-pro` 调用失败与文档一致，但仅凭一次失败不能推断模型能力差异。

### 4.2 RRF 与混合融合

- RRF 原始论文提出用名次融合多个 IR 系统，并报告其优于单个系统和 Condorcet Fuse [5]。Elasticsearch 官方文档给出相同公式 `sum 1/(k + rank)`，说明 RRF 不需要调参、不同相关性指标不必同尺度；`rank_constant` 默认 60；`rank_window_size` 是每个子查询进入融合的候选数，官方明确说“更高的值会提高相关性，但增加性能成本” [6]。
- 混合检索的合理性：官方知识库 FAQ 支持 `embedding`、`keyword`、`mixed` 三种检索方式，`mixed` 为默认 [3]。Anthropic 的 Contextual Retrieval 工程报告也报告 embedding + BM25 优于单独 embedding [12]。Dense Passage Retrieval 论文则表明，在开放域 QA 上，学习到的 dense retriever 在 top-20 命中率上明显优于 BM25 [11]。两者并不矛盾：dense 强，不代表 BM25 无价值；融合的价值取决于语料和查询类型。
- 对本项目：RRF k=60 是官方/论文常用默认；当前诊断中 RRF 已经非常强。没有证据支持为了 rerank 而改变 k 或融合方式；先解决 rerank 分数分辨率。

### 4.3 重排与候选深度

- Nogueira & Cho 的 BERT passage reranker 是经典 cross-encoder 重排工作，在 MS MARCO 等任务上显著提升 MRR，说明“对候选做 query-doc 交互打分”有效 [8]。这支持保留 rerank 组件，而不是完全否定重排。
- Elasticsearch 官方 rescore 文档说明：用昂贵模型重排初始检索的 top（例如 100–500）个文档，而不是全库；`window_size` 控制进入重排的候选数，默认 10；原始查询分数与 rescore 分数可以线性加权组合 [7]。这支持“候选深度是质量/成本旋钮”和“分数混合是合理的工程选项”，但它不是对本项目 41 个 chunk 语料的验证。
- 智谱 `/rerank` 单次最多 128 文档 [1]，当前 20/41 都在限制内。限制本身不是问题；问题是**请求 `top_n=5` 会让 API 只返回 5 条并列结果**，应用层无法做完整并列处理。
- 在本语料中：RRF top-20 覆盖 25/25 required；扩大至 41 无额外收益；只重排 top-5 虽能保 recall，但会放弃从 RRF 6–20 捞回 required 的机会。**因此“保留 top-20 候选、用原始分数、只在输出取 top-5”是当前证据下的折中。**

### 4.4 查询改写与分解

- Ma 等提出 Rewrite-Retrieve-Read：先让 LLM 改写 query，再检索，再交给 reader；在开放域 QA 和多项选择 QA 上报告一致提升 [9]。这说明问题与知识之间的“表述鸿沟”值得用改写处理。
- Least-to-Most Prompting 把复杂问题分解为子问题再逐个求解 [10]，是“分解”思想的原始论文；但它主要针对推理任务，不等于检索系统必须每问都拆。
- 本项目的 Agent 已经有最多 3 轮检索和改写（[retrieval.py](../../backend/app/services/retrieval.py) 调用方、[agent.py](../../backend/app/services/agent.py)）；诊断显示 Agent 并集 required evidence 30/30，最终答案硬门禁通过。**当前瓶颈不在 Agent 查询改写。**
- `direct_retrieval` 指标按设计使用原始问题，不经过改写；如果把查询分解塞进 direct 指标，会改变指标语义，也会让基线不可比。因此不建议把“query decomposition”作为本次 rerank 修复的一部分。

### 4.5 文档标题、上下文与表格表示

- Anthropic 的 Contextual Retrieval 报告：为每个 chunk 生成并前置“chunk-specific explanatory context”，同时用于 embedding 和 BM25，可降低 top-20 检索失败率；其报告的组合（Contextual Embeddings + Contextual BM25 + rerank）进一步降低失败率，并建议在自身语料上实验不同 top-k；报告也提醒“更多 chunk 会给模型带来干扰，有上限” [12]。这是厂商工程报告，不是独立论文。
- 智谱“上下文增强技术报告”同样为每个 chunk 生成包含文档名、章节、实体、指代的“上下文摘要卡片”，与原文绑定后参与检索；报告给出不同文档类型的召回提升（厂商自测，非独立评测）[4]。报告同时指出，若知识库主要是简短、独立的 FAQ/条文，收益可能有限。本项目正是 10 篇短文档、FAQ/规格表为主，且 heading_path 已提供 H1/H2，因此不能把该报告的提升幅度直接外推。
- 本项目的具体缺口：rerank/dense/BM25 输入是 `heading_path + content`，不含 `doc_name`；但 heading_path 已包含文档 H1（如“青禾扫拖机器人 R1 系列产品概览”）和 H2。`doc_name` 是文件名（如 `01-product-overview.md`），语义信息有限。因此“加文档标题”在当前实现里更准确地说是“加文件名”，预计收益低于“加一段由 H1/章节/实体组成的上下文摘要”。
- 表格：当前 chunker 把表头 + 数据行保持在同一 atomic chunk 中；Q01 的 required chunk 实际包含表头和全部行，原始分数下排第 1。**没有证据支持先把 Markdown 表格改成自然语言**；如果未来出现表格列名跨 chunk、或 reranker 对 pipe 表格明显不稳定，再针对表格做实验。任何改变检索文本的方案都要同时考虑 dense、BM25 和 rerank 三种表示，否则会产生表示不一致。
- 替代模型：智谱 `/rerank` 只有 `rerank` [1]；若需要不同模型，只能走托管知识库的 rerank 选项 [2][3]，或自建/引入外部 reranker（如 BGE reranker 系列，见官方 FlagEmbedding 仓库 [14]）。这会增加部署、延迟、数据合规和再基线成本。鉴于原始分数在本语料上已使 required 排到第 1，**没有证据支持现在换模型**。

## 5. 方案比较与优先级

| 方案 | 预期收益 | 风险 | 成本 | 必要验证 | 建议 |
| --- | --- | --- | --- | --- | --- |
| **A. 原始分数 + 完整候选分数 + RRF tie-break** | 本语料 in-sample 20/20、MRR 1.0、nDCG 0.9939；直接修复分数并列 | 原始分数未校准、字段名仍叫 relevance_score；需确认无下游假设 0–1；API 行为可能变化 | 极低：payload 增加 `return_raw_scores`，把 `top_n` 从 5 提高到候选数；模型本来就要给候选打分 | 20 题 direct A/B（2 次）；端到端 2-run baseline；记录 API 原始响应 | **P0，首选** |
| B. 关闭 rerank / RRF-only | 本语料 20/20、MRR 0.975、nDCG 0.974；零重排依赖 | 失去 rerank 从 RRF 6–20 捞回候选的能力；语料变化后可能更差；与当前配置不同，必须新基线 | 极低（配置开关） | 同样需要 direct A/B + 端到端 2-run；不能直接拿历史基线比较 | **安全回退/对照，不作为首选** |
| C. 只在 RRF top-5 内重排 | 保住 RRF top-5 recall；原始分数下本语料 20/20、MRR 1.0、nDCG 0.9939 | 无法修正 RRF top-5 漏掉 required 的情况；默认分数下 MRR 仅 0.804 | 低：减少 rerank 文档数 | 若要作为长期方案，需加入“RRF top-5 漏召回”的回归集 | **P1 备选（延迟敏感时）** |
| D. RRF + rerank 分数融合 | 默认分数探索性 20/20、MRR 1.0、nDCG 0.992；可保留 RRF 信号 | 需要归一化和权重；权重易对 20 题过拟合；与饱和分数混合更脆弱；代码复杂度上升 | 中：排序逻辑、权重版本化 | 预注册权重/网格；留出题或新题验证；与 A 对比；端到端复跑 | **P1 备选；不要先做** |
| E. 候选深度 20→41 | 无（本语料默认 19/20；原始分数 41 与 20 相同） | 更多干扰项、更多 API 响应/延迟 | 中 | 只有 RRF top-20 覆盖不足时才值得 | **不做** |
| F. 查询改写/分解直接进入检索 | Agent 已有改写；并集 recall 30/30；直接指标 20 题不是该瓶颈 | 改变 direct 指标语义；增加 LLM 调用/延迟；可能引入新失败 | 中高 | 需独立定义指标与新基线 | **不做（本次）** |
| G. 加 doc title / 上下文卡片 / 表格转 prose | 厂商报告显示上下文增强可提升召回，但本语料已有 H1/H2、表格完整；预计有限 | 需重索引 dense/BM25/rerank 表示；可能破坏当前 RRF 20/20；上下文可能引入噪声 | 高：重新切分/嵌入/索引/基线 | 独立配置版本、全量重索引、direct + 端到端复跑 | **P2 延后** |
| H. 换更强/替代 rerank 模型 | 原始分数下模型已能把 required 排到第 1；本语料无证据显示语义排序是瓶颈 | `rerank-pro` 不在 `/rerank` 支持范围；自建/外部模型增加运维、延迟、隐私和成本；可能仍受分数输出问题影响 | 高 | 独立模型评估、相同语料 A/B、成本/延迟测量 | **P2 延后；先验证 A 的长尾稳定性** |

### 5.1 建议的 P0 落地形态

在客户端 payload 中增加 `return_raw_scores: true`，把请求的 `top_n` 改为候选池大小（至少 20；`documents` 为 RRF top-20），然后：

1. 在应用层按 `(-score, rrf_rank)` 排序，明确以 RRF rank 作为并列 tie-break，**不要依赖 API 返回顺序**；
2. 取前 5 作为最终结果；
3. 保留现有回退：任何异常/无结果仍回到 RRF top-5；
4. 在 trace/manifest 中记录 `return_raw_scores`、`top_n`、模型名和候选深度，便于复现；
5. 若 UI 展示 `rerank_score`，标注为 raw score（非 0–1 校准分数），或展示相对名次而不是绝对分。

这不是代码任务；本笔记只提出形态。实现时必须按第 6 节验证，不得只改 payload 就宣布完成。

### 5.2 不建议现在做的事

- 不要把 `zhipu_rerank_model` 改成 `rerank-pro` 或 `GLM-rerank-pro`：独立 `/rerank` 文档只枚举 `rerank` [1]。
- 不要为了“保住 recall”就先切到“只重排 RRF top-5”：它可以作为延迟优化，但会放弃从 RRF 6–20 捞回 required 的机会；当前证据也不支持它能改善排序。
- 不要先调 RRF k、融合权重或阈值。当前 20 题上的任何调参都极易过拟合；先解决分数分辨率。
- 不要在未重索引的情况下只改 rerank 输入（例如只加标题），否则 dense/BM25 与 rerank 的文本表示不一致，且无法区分收益来源。
- 不要把 20/20 当作统计保证；20 题的 Wilson 区间仍然很宽。

## 6. 实验协议

### 6.1 预注册

在跑任何新配置前，先写入版本化记录（不要改现有基线目录）：

- 配置版本名（建议 `rerank-raw-scores-v1`）、日期、负责人；
- `embedding_model`、`completion/judge model`、`rerank_model`、`zhipu_base_url`（不记录密钥）、`retrieval_candidates`、`retrieval_top_k`、`rrf_k`、`return_raw_scores`、`top_n`、chunk 参数、eval set 版本、DB snapshot；
- 主指标：direct-retrieval Hit@5、MRR（按现有 top-5 口径）、nDCG@5；主比较对象：当前配置与 RRF-only；
- 接受标准：Hit@5 ≥19/20、nDCG@5 ≥0.80、MRR ≥0.85；且硬门禁全部通过。**阈值不因结果调整。**
- 明确“同一 20 题同时用于诊断和选择”的过拟合风险；若要做融合权重或更复杂方案，必须留出独立题或接受仅有探索性结论。

### 6.2 离线 direct-retrieval A/B

1. 固定 eval set 1.0.0 与 eval DB snapshot（41 chunks）；不要重新切 chunk、不要换 embedding。
2. 对 20 道可回答题，使用原问题、top-5、无 Agent 改写，跑：
   - A：当前配置（默认分数、API top_n=5）；
   - B：RRF-only；
   - C：原始分数 + 完整候选分数 + RRF tie-break；
   - D（可选）：原始分数、只重排 RRF top-5；
   - E（可选）：只在预注册权重下跑一个 RRF+rerank 融合版本，禁止在 20 题上网格搜索后挑最好。
3. 每个变体至少跑 2 次，记录逐题 `ranked_chunk_ids`、required chunk 的 RRF/rerank 名次、分数、耗时；不要只报宏平均。
4. 报告：分子/分母、20 题宏平均、每题的 misses、Wilson 95% 区间（用 [metrics.py](../../backend/app/evaluation/metrics.py) 的 `wilson_interval` 或等价计算）。Hit 从 18/20 到 20/20 只差 2 题，不能据此声称统计显著。
5. 判定：C 必须达到阈值且不低于 B（RRF-only）；如果 C 与 B 在 direct 指标上持平，优先选择 C 的前提是它在端到端与延迟/成本上也不劣，否则保留 B 作为更简单方案。

### 6.3 端到端 2-run baseline

1. 用版本化配置（例如 `rerank-raw-scores-v1`）跑 2 次完整端到端评测；当前仓库配置 `EVAL_RUNS=2`。不要覆盖 `artifacts/eval-baseline/`，新建结果目录/manifest。
2. 保留 30 题、硬门禁与判定口径不变；**不得**为了通过而改阈值、gold label、eval set 或 judge rubric。
3. 每次运行都必须记录：硬门禁（引用结构 100%、claim 引用覆盖 100%、无依据项 0/12、hallucination 0/10、不足文档 0/5、run_errors 0）、Agent 并集 evidence recall、all-required-found、direct Hit@5/MRR/nDCG、答案软指标、rerank_error、run_error。
4. 接受标准：两次运行的硬门禁**都**通过；检索软目标 Hit@5 ≥19/20、nDCG@5 ≥0.80、MRR ≥0.85；Agent evidence recall ≥0.90、all-required-found ≥0.85；无未解释的 `run_error` 或 `rerank_error`。如果任一次硬门禁失败，不合并、不上线，回到诊断。
5. 报告两次运行的逐题结果、中位数与最小/最大值，**不选最好一次**；如果两次结果差异大，先查 API 稳定性、并列处理和 trace。
6. 等端到端通过后，再决定是否把 `return_raw_scores` 的结果作为新基线冻结；旧基线仍保留用于追溯，但不要把不同配置混在一起比较。

### 6.4 回退与禁止事项

- 回退：保留 `RERANK_ENABLED` 开关；若原始分数导致异常、延迟不可接受或硬门禁失败，回退到当前配置并记录原因；不要在生产中静默切换模型。
- 不要：改阈值来适配 eval；改 eval set/gold label；用 20 题反复试权重后只报最好结果；用“关闭 rerank”与“开启 rerank”的旧基线混比；用 `rerank-pro` 未验证的别名；把“更多候选”当作默认改进；把单次 20/20 宣传为统计保证。
- 报告字段已单独修正为 `mrr_at_5`；rerank 方案另行提交，避免混入同一变更。若未来要改为真正的 MRR@10，需要另行定义 top-10 口径并版本化重跑。

## 7. 仍需用户决策

1. 是否接受**原始分数仅用于排序**（不当作 0–1 置信度、不用于阈值/门禁），以及在 UI 中是否需要改标签？目前代码中没有下游把 `rerank_score` 当阈值使用，但这是产品语义确认。
2. 是否同意把请求从 `top_n=5` 改为返回完整 RRF top-20 分数并在应用层 tie-break？这仍属于 rerank 配置变更，需要新版本基线。
3. 是否接受“保留 RRF top-20 候选 + 原始分数”作为长期方案，而不是只重排 top-5（延迟更低）或 RRF-only（更简单）？
4. 是否要先增加一个小型冻结题/留出题集，再考虑任何融合权重或查询分解调参？当前 20 题不足以支撑复杂调参。
5. 已处理：报告字段修正为 `mrr_at_5`（实际 top-5）；是否另行实现真正的 MRR@10 仍需决策。
6. 是否在原始分数修复后再投入“上下文卡片/标题/表格转 prose”的重索引实验，以及是否愿意承担新基线成本？
7. 是否评估替代 reranker（自建 BGE 或外部 API）？本语料暂未看到必要性；若评估，需先定义数据合规、延迟、成本与回归标准。
8. 端到端 2-run 验收由谁签字、在什么时间窗内完成；若两次运行中一次硬门禁失败，是否按“零容忍”直接阻断本次上线？

## 参考来源

[1] 智谱AI开放文档. *文本重排序*（`POST /paas/v4/rerank`；`model` enum 仅 `rerank`；`query` ≤4096 字符；`documents` ≤128 条、单条 ≤4096 字符；`top_n` 默认 0；`return_raw_scores` 默认 FALSE）. https://docs.bigmodel.cn/api-reference/%E6%A8%A1%E5%9E%8B-api/%E6%96%87%E6%9C%AC%E9%87%8D%E6%8E%92%E5%BA%8F 。访问日期：2026-12-23。

[2] 智谱AI开放文档. *知识库服务计费*（托管知识库“开启重排”列 `GLM-rerank-pro`、`GLM-rerank`、`bge-reranker-large`）. https://docs.bigmodel.cn/cn/guide/tools/knowledge/price.md 。访问日期：2026-12-23。

[3] 智谱AI开放文档. *知识库 FAQ*（知识库检索 `rerank_status: 1`；查询重写、扩召、上下文增强；`embedding`/`keyword`/`mixed` 检索；知识库计费中的 GLM-rerank/rerank-pro）. https://docs.bigmodel.cn/cn/faq/knowledge-base.md 。访问日期：2026-12-23。

[4] 智谱AI开放文档. *上下文增强技术报告*（为 chunk 生成文档名/章节/实体/指代的上下文卡片并参与检索；厂商自测召回提升）. https://docs.bigmodel.cn/cn/guide/tools/knowledge/contextual.md 。访问日期：2026-12-23。

[5] Gordon V. Cormack, Charles L. A. Clarke, Stefan Büttcher. *Reciprocal Rank Fusion outperforms Condorcet and individual Rank Learning Methods*. SIGIR 2009. https://dl.acm.org/doi/10.1145/1571941.1572114 。访问日期：2026-12-23。

[6] Elastic. *Reciprocal rank fusion*（RRF 公式、`rank_constant` 默认 60、`rank_window_size` 提高相关性但增加成本）. https://www.elastic.co/docs/reference/elasticsearch/rest-apis/reciprocal-rank-fusion 。访问日期：2026-12-23。

[7] Elastic. *Rescore search results*（用更昂贵算法重排 top 100–500；`window_size` 默认 10；原始分与 rescore 分可线性加权）. https://www.elastic.co/docs/reference/elasticsearch/rest-apis/rescore-search-results 。访问日期：2026-12-23。

[8] Rodrigo Nogueira, Kyunghyun Cho. *Passage Re-ranking with BERT*. arXiv:1901.04085. https://arxiv.org/abs/1901.04085 。访问日期：2026-12-23。

[9] Xinbei Ma, Yeyun Gong, Pengcheng He, Hai Zhao, Nan Duan. *Query Rewriting for Retrieval-Augmented Large Language Models*. arXiv:2305.14283（EMNLP 2023）. https://arxiv.org/abs/2305.14283 。访问日期：2026-12-23。

[10] Denny Zhou, Nathanael Schärli, Le Hou, Jason Wei, Nathan Scales, Xuezhi Wang, Dale Schuurmans, Claire Cui, Olivier Bousquet, Quoc Le, Ed Chi. *Least-to-Most Prompting Enables Complex Reasoning in Large Language Models*. arXiv:2205.10625（ICLR 2023）. https://arxiv.org/abs/2205.10625 。访问日期：2026-12-23。

[11] Vladimir Karpukhin, Barlas Oğuz, Sewon Min, Patrick Lewis, Ledell Wu, Sergey Edunov, Danqi Chen, Wen-tau Yih. *Dense Passage Retrieval for Open-Domain Question Answering*. arXiv:2004.04906（EMNLP 2020）. https://arxiv.org/abs/2004.04906 。访问日期：2026-12-23。

[12] Anthropic. *Contextual Retrieval*（为 chunk 前置文档/章节上下文；Contextual Embeddings + Contextual BM25 降低 top-20 失败率；结合 rerank 的厂商工程报告；提醒更多 chunk 有干扰上限）. https://www.anthropic.com/research/contextual-retrieval 。访问日期：2026-12-23。

[13] 智谱AI开放文档. *API 定价*（`Rerank` 重排序模型 4K；知识库服务中 `GLM-rerank-pro` 多模态重排序）. https://docs.bigmodel.cn/cn/guide/start/pricing.md 。访问日期：2026-12-23。

[14] BAAI / FlagOpen. *FlagEmbedding*（BGE 检索与 reranker 模型官方仓库）. https://github.com/FlagOpen/FlagEmbedding 。访问日期：2026-12-23。
