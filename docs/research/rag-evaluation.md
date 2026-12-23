# 知识库问答的 RAG 评测调研与离线评测方案

> 项目：客服团队内部知识库问答工具（本地 Web Demo）。
> 阶段：技术调研。调研与链接访问日期：2026-12-23。
> 约束基线：单一知识库、10 篇 Markdown、30 题（20 可回答 / 10 不可回答）、中文单轮、最多 3 轮检索；每条事实性陈述必须带系统校验过的引用；无可靠依据以“不知道”拒答；报告为 JSON + Markdown。
>
> **后续决策（2026-12-23）**：技术方案已确认 judge 使用 DeepSeek、人工复核采用“基础样本 + 异常题”且仅由需求方 1 人完成；最终阈值与抽样方案见 [rag-eval-thresholds.md](rag-eval-thresholds.md) 以及 [tech-design.md](../tech-design.md) 第 8 节。本文早期“独立 judge / 全量 30 题复核”的建议不再作为本期执行口径。

## 0. 结论摘要

1. 评测应同时保留**端到端指标**（用户看到的答案正确性、拒答）和**组件指标**（检索证据覆盖、faithfulness、引用质量）；前者对应验收，后者用于定位“没检索到”还是“检索到但没答好”。[4][5][12]
2. 检索侧用 Recall@k、Hit@k、nDCG@k、MRR 评测，但必须区分“检索组件用原问题跑 top-k”和“Agent 三轮检索的并集”，并允许用引用原文片段而非只靠 chunk id 判定命中。[5][13]
3. 生成侧的核心不是 BLEU/ROUGE，而是：claim 级 faithfulness、答案要点正确性、引用覆盖/召回/精确率、拒答与部分作答行为；这正好覆盖本项目“不得用模型自身知识补全”的约束。[2][4][5][7]
4. 30 题适合做机制验收与回归，不适合做统计意义上的效果证明；建议全部 30 题做人工复核，并报告计数、分母与 Wilson 置信区间。

## 1. 为什么区分检索、生成、端到端

RAG 是检索器与生成器的组合，只看一个端到端分数会把三类问题混在一起：检索没召回、检索召回了但生成没用、生成正确但引用了错误片段。RAGChecker 因此同时给出整体、检索器、生成器三组指标，并发现检索变强会引入新噪声，二者存在权衡 [5]。RAGBench 将检索侧的 context relevance 与生成侧的 utilization、adherence、completeness 分开，并指出 LLM 判分在部分任务上不如微调的小模型 [4]。CRUD-RAG 也明确指出，既有基准多只评 LLM，忽略检索器和知识库构建的影响 [12]。

组件指标与端到端指标是互补关系：组件指标可解释、可单点调参，但不能直接代表用户价值；端到端指标直接对应“答得对不对、该拒答时是否拒答”，却难以定位原因。RAGBench 把“带参考答案、用 EM/ROUGE 等评端到端”的数据集与“用于诊断的评测框架”视为两类工具 [4]。对本项目，建议固定三层：**检索证据覆盖 → 引用与忠实性 → 答案正确性与拒答**；其中“引用结构校验”是系统可强制执行的硬门禁，应与“语义上是否真的支持”分开报告。

## 2. 检索指标

设某题的标准依据片段集合为 R，检索返回的前 k 个片段为 top-k。以下为通用定义（R 中片段数可为 1 或多条）：

| 指标 | 定义 | 适用场景与注意点 |
| --- | --- | --- |
| Hit@k | top-k 中至少命中一条 R 记为 1，否则 0；对题目取平均 | 最宽松，回答“能不能捞到”；不能反映覆盖了多少依据。 |
| Recall@k | `\|R ∩ top-k\| / \|R\|` | 多片段/多文档题的主指标；能反映“依据是否找全”。 |
| Precision@k | `\|R ∩ top-k\| / k` | 衡量上下文是否被无关片段占满；k 固定时，多依据题会自然偏低；分母按实际返回数计算亦可，但要在报告中固定口径。 |
| MRR | 第一条相关片段名次的倒数 `1/rank`，对题目取平均 | 只关心“第一条相关片段排得多靠前”；忽略后续依据，不适合单独评价多跳题。 |
| nDCG@k | `DCG@k / IDCG@k`，`DCG@k = Σ rel_i / log2(i+1)` | 允许分级相关性（如 must-have=2、supporting=1），适合多依据排序；需要标注分级并固定理想排序。 |
| MAP | 各相关片段位置上的 precision 的平均，再对题目平均 | 只适合二值相关；可在多依据题中作为补充，首期可不用。 |

这些是检索评测的常用口径，BEIR 等检索基准以 nDCG、Recall@k 等为核心 [13]；RAGChecker 也讨论了 Recall@k/MRR 依赖标注片段与固定切分的问题 [5]。因此需要补充两点：

- **从“标准依据片段”计算**：评测集为每条依据保存 `doc_id`、原文 `quote`（逐字摘录）、所在标题/位置，以及 `grade`（required/supporting）。切分后，将 quote 做空白归一化，用“包含”或足够高的字符重合度映射到 chunk；一条 quote 跨多个 chunk 时可拆成多条依据，或按“任一命中即算命中”避免切分差异放大惩罚。切分参数、知识库快照和映射规则必须随报告记录，否则不可比较。
- **组件与 Agent 分开**：建议同时计算（a）**检索组件**：以原始问题为 query 的 top-k；（b）**Agent 实际检索**：最多 3 轮中所有 query 返回结果的并集，计算证据覆盖率 `Agent Evidence Recall`（所有 required 依据在并集中出现的比例）和 `All-Required-Evidence Found`（多依据题是否找全）。前者用于调 embedding/检索，后者用于解释最终答案。10 篇文档的语料很小，文档级召回可能饱和，应以 chunk 级指标为主；RAGChecker 还提示 chunk 级指标会被切分方式影响，最好辅以“gold 答案 claim 是否被检索上下文覆盖”的 claim-level 覆盖率 [5]。

首期可用 k=5（另报 @3 观察排序质量）；MRR 用前 10 个候选。主口径的 Recall@k 与 Hit@k 只计 required 依据；supporting 依据仅用于 nDCG 分级和辅助分析。检索指标只在可回答题（含多跳/部分题）上计算；不可回答题不设“必须命中”，但可记录是否误召回相关但不足的干扰片段，用于分析拒答。

## 3. 生成与回答指标

### 3.1 Faithfulness / groundedness

将回答拆成原子事实性 claim（最小可独立核验的陈述；纯拒答、礼貌语、过渡语不算），逐条判断是否被检索上下文蕴含（entailment）。faithfulness = 被检索上下文支持的 claim 数 / 全部 claim 数 [2][4]。RAGBench 的 adherence 是更严格的“全部回答都被上下文支持”的布尔标签，同时提供 span 级标注 [4]；RAGChecker 用 claim 抽取 + claim entailment 计算 faithfulness、hallucination 等 [5]。TruLens 的 groundedness 属于同一类指标 [6]。

本项目需区分两个口径：**context faithfulness** 看 claim 是否被“本次所有检索返回片段”支持；**citation-conditioned 支持** 看 claim 是否被它的引用片段支持（即下节 citation recall）。前者能发现“答案其实有依据但没引”，后者能发现“引了但不支持”。两者都低说明生成或检索失败，前者高后者低说明引用行为有问题。

### 3.2 Answer correctness 与 answer relevance

中文自由文本不宜用 BLEU/ROUGE 或字符串精确匹配作为主指标，因为同义改写、语序变化会造成误罚。建议以评测集的 `key_points`（标准答案要点）为评分单元：每条要点标 0/1/2（缺失/部分/完全），按要点权重汇总为答案正确性；同时报告“全要点完全正确”的题目比例，避免平均分掩盖漏点。RAGChecker 的整体指标正是对“回答 claim 与标准答案 claim”做 precision/recall/F1 [5]；RAGAS 后续也提供 factual correctness 等需要参考答案的指标 [2]。answer relevance 则判断回答是否直接回应问题、是否夹带无关内容；它适合作为诊断项，首期不作为硬门禁（TruLens 将其列为 RAG Triad 之一 [6]）。

### 3.3 引用质量：结构、覆盖率、recall、precision

ALCE 将引用质量定义为：citation recall 判断输出是否被所引片段支持，citation precision 找出无关引用；它用 NLI 模型判断“所引片段能否蕴含该陈述”，并按陈述和引用分别聚合 [7]。本项目的引用约束更强，建议拆成四种检查：

1. **结构有效性（系统校验，硬门禁）**：引用编号能解析到引用条目；引用条目对应同一 Trace 中实际检索返回的片段；片段文本存在且与检索结果一致。无效引用按需求不展示；评测仍记录“模型尝试引用的无效引用数”作为诊断，最终展示层的结构有效性必须为 100%。
2. **事实性陈述覆盖率**：所有事实性 claim 中，至少带一个结构有效引用的比例。它检验“逐条引用”是否落实，不涉及语义。
3. **Citation recall（语义召回）**：事实性 claim 中，其引用片段的集合整体能蕴含该 claim 的比例；无引用或引用不支持都记 0。可参考 ALCE 的陈述级定义 [7]。
4. **Citation precision（语义精确率）**：所有引用中，真正支持所附 claim 的比例；既要处理“多引了一个无关片段”，也要避免惩罚多跳 claim 所必需的多条引用（可采用 ALCE 的“移除该引用后是否仍被其余引用支持”的判定思路 [7]）。本项目要求每条引用可核对，因此对语义无关引用应从严。

此外，`uncited factual claim rate` 与 `citation recall` 的差值可用于定位“没做引用”；如果某题回答正确但所有支持事实都无引用，应视为引用覆盖率失败，而不是只记答案正确。

### 3.4 拒答 / abstention 指标

建议把每题的标准动作标为 `answer`、`refuse` 或 `partial`，并计算：

- **Refusal accuracy**：10 道不可回答题中，最终回答以“不知道/未找到可靠依据”为核心且不夹带无依据事实性 claim 的比例。仅出现“不知道”但继续输出事实性内容，不算通过。
- **False refusal rate**：20 道可回答题中，本应作答却整题拒绝的比例；它衡量可用性，不能为了“拒答准确”而牺牲。
- **Hallucinated answer rate**：不可回答题中，输出了任何无依据事实性 claim 的比例。CRAG 的评分体系明确区分 missing 与 hallucination，并对幻觉给予更高惩罚 [9][10]；其官方评分档位（perfect/acceptable/missing/incorrect）可作为中文“部分正确/缺失/错误”档位的参考 [10]。
- **Abstention precision**：所有拒答中“正确拒答”的比例，可作为误拒答的补充诊断。
- **Unsupported claim rate**：所有题目中，不被检索上下文支持的事实性 claim 占比（即 1 - context faithfulness）；这是“不得用模型自身知识补充”的直接度量。

RGB 把 negative rejection 作为 RAG 的四种基本能力之一，并发现现有模型在该能力上明显不足 [8]；这与本项目的“有两类不可回答题”高度相关。

### 3.5 部分有依据与多跳题

- **部分作答**：在 `key_points` 之外，为每题增加 `unsupported_subquestions`，标注“题中确实问到、但知识库无依据”的子问题；同时标注“必须拒答的点”。评分分开计算“有依据点子”的覆盖率与“无依据点子”的拒答率；只有前者答全、后者明确说不知道、且未对无依据部分编造事实，才算部分作答成功。部分题不能按整题拒答或整题通过处理。
- **多跳/多文档**：依据用 `required` 与 `supporting` 区分；除 Recall@k 外，计算 `All-Required-Evidence Found`。答案正确性按跨文档的 key points 评分；引用侧计算 `required evidence 被至少一条 claim 引用` 的比例，确保综合题不是只答了一半。多跳题的检索失败与推理失败应分别由证据覆盖和答案要点覆盖体现。

### 3.6 指标框架的定位与局限

| 框架/工作 | 测什么 | 对本项目的借鉴 | 局限或不能直接照搬之处 |
| --- | --- | --- | --- |
| RAGAS [1][2] | faithfulness、answer relevance、context relevance；后续有 context precision/recall、factual correctness、noise sensitivity 等 | claim 级 faithfulness、上下文精确率/召回率、答案正确性的概念与命名 | 依赖 LLM judge 与 claim 抽取；部分指标需要参考答案；原始指标族不覆盖“引用指针是否真实”和拒答行为，需本项目补足 |
| TruLens RAG Triad [6] | context relevance、groundedness、answer relevance | 用三元组分诊检索/生成；groundedness 与 faithfulness 同义 | 三元组不直接评拒答、引用结构校验与多跳证据覆盖；实际落地需自行加反馈函数 |
| ARES [3] | context relevance、answer faithfulness、answer relevance；用合成数据训练轻量 judge，并用少量人工标注做预测驱动推断（PPI） | 判分器校准、小样本下报告不确定性、跨领域检查 | 需要合成训练数据与人工标注；训练与运维成本对 30 题 Demo 偏高；不评引用定位 |
| ALCE [7] | 带引用生成：fluency、correctness、citation recall/precision | 引用召回/精确率的 NLI 定义；多引用与多来源综合的处理思路 | 英文数据集与大规模检索语料；NLI 判分对中文、对部分支持/多跳支持需另行验证；不评“不知道”拒答 |
| RAGChecker [5] | claim 级整体、检索器、生成器指标（claim recall、context precision、faithfulness、noise sensitivity、hallucination、self-knowledge、context utilization 等） | 最贴近本项目“可解释 + 定位组件”的目标；可直接借用 claim 级整体 F1 与检索 claim 覆盖率的概念 | 需要标准答案做 claim 对齐；claim 抽取与蕴含判断有成本与误差；检索指标仍受切分影响；不评“不知道”拒答与引用 UI 指针 |

## 4. 代表性公开基准/框架

| 名称 | 主要内容 | 可借鉴 | 不能直接照搬 |
| --- | --- | --- | --- |
| RAGAS [1][2] | 面向 RAG 的自动评测指标族，最初强调 reference-free | claim 级 faithfulness、context relevance/recall、factual correctness 等指标设计 | 指标准确性依赖 judge；拒答、引用结构、成本约束需要本项目自建 |
| ARES [3] | 合成数据 + 微调轻量 judge + PPI 的自动 RAG 评估 | judge 校准、少量人工标注降低偏差、报告不确定性 | 需要合成训练集与人工标注，规模远超 30 题 Demo |
| RGB [8] | 中英双语，按噪声鲁棒、负例拒答、信息整合、反事实鲁棒四个测试床评 LLM | 负例拒答、信息整合题的设计；中文场景有参考价值 | 评的是生成器能力；语料和题目由论文构造，项目不应直接借用其题；不覆盖引用与组件级检索 |
| CRAG [9][10] | 4,409 对问答、5 领域、8 类问题，含 mock Web/KG API 与动态事实 | 拒答/缺失/幻觉分开评级；按问题类型分层报告；动态与长尾问题的意识 | 面向开放域 Web/KG，依赖可检索的动态 API；本项目是封闭小知识库，评分仍需本地化 |
| MultiHop-RAG [11] | 多跳查询基准，带标准答案与 supporting evidence，评测检索与推理 | 多跳题的 supporting evidence 标注、检索与回答分开评 | 英文新闻语料、语料规模远大于本项目；不能直接迁移题目与阈值 |
| RAGBench [4] | 10 万条、5 领域（含客服）、TRACe 四指标：utilization、relevance、adherence、completeness | 客服领域题; 生成侧 adherence + 完整性；span 级标注与可解释性 | 需要大规模标注/训练；TRACe 依赖 span 级依据，30 题手工可行但成本高于要点标注 |
| RAGChecker [5] | claim 级整体 + 检索/生成诊断指标，有与人工判断的相关性验证 | 组件归因、claim 级 F1、self-knowledge/噪声敏感性等诊断 | 需要标准答案与 claim 抽取模型；阈值和指标不宜直接套用 |
| CRUD-RAG [12] | 中文 RAG 基准，按 Create/Read/Update/Delete 四类任务评测系统各组件 | 中文语料与“检索器/上下文长度/知识库构建都影响 RAG”的视角 | 任务是生成、更新、摘要等，超出本项目单轮问答；新闻语料与客服知识库差异大 |

BEIR 提供 18 个数据集的异构零样本检索评测 [13]；KILT 在同一 Wikipedia 快照上同时评下游任务与 provenance [14]。二者适合借鉴检索指标与“检索质量影响下游”的评测框架，但其语料规模、语言和领域都与 10 篇客服文档不同，不能把其排名或阈值直接迁移。总体上，30 题应借鉴这些工作的**指标定义、场景切片和人工校准方法**，而不是直接套用其数据、分数或通过线。

## 5. LLM-as-a-judge 的做法与偏差

常见做法有三类：逐点打分（pointwise rubric）、成对比较（pairwise）、claim 级蕴含/支持判断。G-Eval 用 chain-of-thought + form-filling 让 GPT-4 按 rubric 打分，并发现 LLM 评分会偏向 LLM 生成的文本 [18]；RAGAS 用 LLM 做 claim 抽取与支持判断 [1][2]；ARES 用合成数据微调 judge，并用 PPI 校正预测误差 [3]；ALCE 则用 NLI 模型判断引用支持，减少生成式 judge 的自由裁量 [7]。

已有一手研究报告了这些偏差：MT-Bench 系统讨论了 position bias、verbosity bias、self-enhancement bias 与有限推理能力，并给出缓解方法 [15]；对回答顺序的操纵可以显著改变排名 [16]；Panickssery 等发现 LLM 评估者能识别自己的输出，并线性相关地偏好自己的生成 [17]。此外，LLM judge 存在非确定性，换模型、换 prompt 或换版本都可能改变分数。

缓解建议（按本项目可行性排序）：

1. **生成与判分分离**：判分模型不要与生成最终回答的模型完全相同，优先选不同厂商/不同模型家族；至少记录 judge 模型、版本、prompt 版本、温度和重复次数。这是针对 self-preference 的直接措施 [15][17]。
2. **缩小评分自由度**：优先用 0/1 的 claim 支持判断和明确的要点清单，少用 1–10 总评分；rubric 必须写明“无依据即 0”“纯拒答不算事实 claim”等边界。G-Eval 的说法是用 rubric/CoT 提升与人的相关性，但仍需校验 [18]。
3. **顺序与长度控制**：成对比较时交换顺序并取平均；逐点评分时避免“越长越好”的提示，长回答只按 claim 计分，不按篇幅计分 [15][16]。
4. **校准与人工抽检**：先用一小批人工标注做 judge 校准，报告一致率与分歧案例；本项目 30 条回答人工复核是可行的。ARES 的 PPI 提供了“少量人工标注 + 统计校正”的正式方法，但首期可先用简单的一致率抽检 [3]。
5. **稳定运行**：固定模型版本、温度尽量为 0、同一 prompt/解析器；对关键判分重复 2–3 次，报告多数票或分歧率。若模型或 prompt 变更，应在报告中视为新评测配置。
6. **NLI/规则与 LLM 交叉验证**：引用结构用规则校验；语义支持可用 judge 主判、人工抽检，后续再考虑中文 NLI 模型辅助。ALCE 的经验说明 NLI 适合做引用支持判定，但其局限也需按本项目语言验证 [7]。

## 6. 针对本项目的可落地离线评测方案

### 6.1 评测集字段

在需求规定的“标准答案 + 依据片段”上，建议至少包含：

| 字段 | 说明 |
| --- | --- |
| `id`、`question` | 题号与中文问题；题号稳定，便于回归对比。 |
| `category` | `answerable` / `unanswerable_none` / `unanswerable_insufficient`，保持 20/10，其中不可回答再分 5/5。 |
| `subtype` | `single` / `multi_chunk` / `multi_doc` / `partial` / `distractor` 等，用于分层报告。 |
| `answerability_scope` | `full` / `partial` / `none`；`partial` 表示部分子问题有依据。 |
| `expected_action` | `answer` / `refuse` / `partial`。 |
| `gold_answer` | 供人工核对和 judge 参考的标准答案，不作为字符串匹配目标。 |
| `key_points` | 评分要点列表，每条含 id、要点文本、权重、对应 evidence id、是否 required。 |
| `unsupported_subquestions` | 部分题中“应明确拒答”的子问题；可与 key_points 对照。 |
| `evidence` | 列表，每条含 evidence id、`doc_id`、原文 `quote`、标题/位置、`grade`（required/supporting）、支撑哪些 key points。 |
| `distractor_evidence` | 与问题相关但不足以回答的片段；用于检验“不足文档不展示”与噪声敏感性。 |
| `notes` / `version` | 标注说明、歧义记录、评测集版本；报告必须带版本。 |

为了同时检验部分作答，建议在 20 道可回答题中安排 2–3 道 `answerability_scope=partial` 的题（仍计入可回答题）并配套 `unsupported_subquestions`；若不接受在 20 题内混入部分题，则需在技术方案中另设类别或另行说明该能力未被首期评测覆盖。**这是需在技术方案中确认的事项**。5 道“有相关内容但不足”的不可回答题必须带 `distractor_evidence`，且标准动作是拒答而非部分作答。

### 6.2 需要从 Trace 提取的预测字段

评测脚本只读离线 Trace / 导出记录：问题、最终回答文本、回答中的引用标记与引用条目（chunk id、doc id、quote）、是否拒答、每轮 query 与检索结果（含排名/分数）、最终传给生成模型的上下文、耗时、prompt/completion token、模型与 prompt 版本、错误标记。没有稳定的 chunk id 和 quote，就无法同时评测“检索命中”和“引用结构有效性”。API 失败、超时、解析失败应单独记为 `run_error`，不要混入拒答或答案错误；否则会把运维故障误判为模型能力。

### 6.3 计算口径与聚合

- **检索**：按第 2 节，分别计算原始问题 top-k 与 Agent 三轮并集；首期 k=5，另报 k=3 和 MRR@10。多依据题报告 `All-Required-Evidence Found`。建议按 `subtype` 和 `category` 分层，不能只给总体。
- **答案**：按 key points 计算覆盖率与全对率；faithfulness/引用指标按 claim 计算。聚合时先算每题再对题目取宏平均，避免长回答在 claim 池中占更大权重；同时可附 claim 池化结果作诊断，但不要作为唯一口径。
- **引用**：结构有效性用确定性规则；语义支持用经校准的 judge；引用 recall/precision 的定义见 3.3。对“引用错误但答案正确”的题，不允许被总正确答案掩盖。
- **拒答**：10 道不可回答题逐题给通过/失败，同时分别报告 5 道“完全无关”和 5 道“相关但不足”的结果；后者更能检验“有相关内容也不硬答”。可回答题计算 false refusal；拒答不设“部分分”。
- **部分/多跳**：逐题报告支持点覆盖、未支持点拒答、多文档依据覆盖；样本很少，首期只作明细和描述，不单独设统计门禁。
- **报告**：JSON 放机器可读的 run 元数据、聚合指标、逐题结果和原 claim/引用明细；Markdown 放摘要、分层表、失败案例和人工复核结论。每个比例都带分子/分母。

### 6.4 建议的首期指标与阈值（初稿，冻结前需跑基线）

| 类别 | 指标 | 建议首期目标 | 说明 |
| --- | --- | --- | --- |
| 结构 | 展示引用的结构有效性 | 100% 硬门禁 | 可由系统规则保证；另报模型尝试引用的无效引用数。 |
| 检索 | Evidence Recall@5（Agent 并集） | ≥ 0.90（按 required 证据 micro 平均；另报 20 题中依据全找回的题数） | 检索侧主指标；同时参考组件 top-k 召回。 |
| 检索 | Hit@5 / nDCG@5 / MRR@10 | Hit@5 ≥ 0.95；nDCG@5 ≥ 0.80；MRR@10 ≥ 0.85 | 排名指标，首期作趋势与诊断。 |
| 答案 | key-point 覆盖率（可回答题） | ≥ 0.85 | 按要点权重；同时报告全要点正确率。 |
| 答案 | 全要点正确率（可回答题） | ≥ 0.75 | 防止平均分掩盖漏点。 |
| 生成 | context faithfulness | ≥ 0.95 | claim 级；不可用模型自身知识补充。 |
| 引用 | 事实性 claim 引用覆盖率 | 100%（需求硬约束） | 逐条引用；若模型无法稳定做到，需由技术方案定义兜底，不应降低验收标准。 |
| 引用 | citation recall / precision | ≥ 0.90 / ≥ 0.95 | 语义支持由 judge 校准后计算。 |
| 拒答 | Refusal accuracy（10 题） | ≥ 0.90（至少 9/10） | 5 道“相关但不足”应单独报告。 |
| 拒答 | False refusal（20 题） | ≤ 0.05（至多 1/20） | 防止“一律不知道”。 |
| 拒答 | Hallucinated answer rate（10 题） | ≤ 0.05（至多 1/10） | 按“出现无依据事实性 claim”计。 |
| 部分 | 部分作答成功率 | 首期只报告，不设门禁 | 题量仅 2–3 道，不足以设稳定阈值。 |
| 多跳 | All-Required-Evidence Found、多文档引用覆盖 | 首期只报告/诊断 | 题目少；先观察再冻结。 |

阈值说明：以上是建议值，不是文献结论。建议先跑 2–3 次基线，记录方差和人工复核结果，再在技术方案中冻结；**结构有效性、引用覆盖率**这类可由规则保证的指标适合做硬门禁，judge 类指标更适合做目标值与回归告警。由于样本只有 30 题，优先使用“至少 X/Y 题”的计数表达，阈值应随评测集扩充重新校准。

### 6.5 首期必备与可后续再做

**首期必备**：结构化评测集（含 key_points、evidence、unsupported_subquestions、distractor_evidence）；检索 Evidence Recall@5 / Hit@5 / nDCG@5 / MRR@10（组件与 Agent 两口径）；结构引用有效性、事实性 claim 引用覆盖率、context faithfulness、citation recall/precision；答案 key-point 覆盖与全对率；拒答 accuracy、false refusal、hallucinated answer rate；部分题与多跳题的逐题明细；JSON/Markdown 双格式报告与 run 元数据；全部 30 题人工复核或明确的抽检记录。

**后续可做**：answer relevance、fluency；RAGChecker 的 context utilization、noise sensitivity、self-knowledge、context precision；TRACe 的 completeness；ARES 式 PPI 与 judge 微调；成对比较与统计显著性；MAP、分级 nDCG 的细粒度评估；更多部分/多跳/反事实/歧义题；把评测集扩充到 100+ 题并做训练/验收分离；judge 与人工一致率的持续监控。

## 7. 小样本与自动评测的局限

- **统计不确定性**：30 题、10/20 的分组、5 题的子组，比例很不稳定。按 Wilson 95% 区间，10 题中 9 题通过（90%）约为 60%–98%，20 题中 18 题通过（90%）约为 70%–97%，20 题全过（100%）也只有约 84%–100%。因此报告必须给计数与区间，不能把 90% 当作精确能力值，也不宜用 30 题去证明两个方案有显著差异。
- **样本与题源偏差**：文档和题目均为自造，题目可能偏向文档中的显眼表述；10 篇文档使检索过于容易；多跳、部分、相关但不足等题型数量很少；不能据此推断真实客服场景的泛化效果。需求文档本身也把“规模有限、自造内容与真实场景有差异”列为风险。
- **自动判分误差**：claim 的切分粒度、同义改写、部分支持、跨句指代都会影响 judge；语义 citation precision 可能因多跳/多引用而误罚；拒答识别如果只靠关键字，会漏掉“先说不知道再补事实”的情况；引用结构校验依赖 chunk id 与 quote 一致性，改切分或改文档会使旧快照失效。对这些点应保留“人工判定”字段，并在报告中公开判分版本与提示。
- **人工复核建议**：首期 30 题规模完全可承受全量人工复核。至少应覆盖：全部 10 道不可回答题、全部部分/多跳题、全部自动判分失败或低分题、以及按固定抽样规则抽出的通过题；同时报告 judge 与人工在抽样上的一致率及分歧案例。人工复核还应检查“引用片段能否真的支持该句”和“部分题是否对无依据部分明确拒答”，这两点最容易由自动指标漏掉。
- **报告可靠性声明（建议写入报告的固定段落）**：本报告基于自建的 X 题评测集和当时的知识库/切分快照；指标是描述性结果，受小样本、自造题和 judge 版本影响，不构成对真实客服场景总体性能的无偏估计；judge 仅作为辅助，人工复核范围为……；任何模型、prompt、切分、评测集变更都应视为新配置并重新跑基线。

## 8. 需在技术方案中继续决定的问题

1. **judge 选型与分离**：是否使用与 DeepSeek 生成模型不同厂商的模型？使用哪个版本、温度、重复次数与聚合规则？是否允许把 DeepSeek 用作 judge（存在 self-preference 风险）[15][17]。
2. **judge rubric 的精确边界**：claim 如何切分；什么算“事实性陈述”；0/1/2 分如何界定；“不知道”识别规则；多引用/多跳支持的判定；部分支持如何计分。
3. **部分题的安排**：是否在 20 道可回答题内放入 2–3 道部分题；若不放，是否另设类别或明确首期不覆盖部分作答；5 道“相关但不足”的干扰片段如何标注和评测。
4. **检索口径**：k 的取值、chunk 大小/重叠、quote 到 chunk 的映射规则、组件 top-k 与 Agent 并集哪个作为主口径；MRR/nDCG 是否使用分级相关性。
5. **引用校验的语义层**：结构校验已由系统完成；语义支持由 judge 还是 NLI、判分提示与人工抽检比例为何；对“引用集合整体支持”的判定是否采用 ALCE 的移除测试。
6. **统计门禁与阈值**：是否采用 6.4 的初值；哪些指标为硬门禁、哪些为软目标；是否使用 Wilson 区间、全对率、按题通过率；基线跑几次后冻结。
7. **数据格式与版本**：评测集用 JSON/YAML 的哪种结构；知识库快照、chunk 配置、查询/检索模型/提示版本如何进 run 元数据；API 失败与超时如何处理。
8. **人工复核与 judge 校准流程**：谁复核、复核哪些题、如何记录分歧、是否计算一致率；是否建立小规模人工标注集用于 judge 校准。
9. **报告内容**：JSON 字段与 Markdown 版式；逐题明细是否包含 claim/引用的完整列表；是否保存每次运行的原始 Trace 引用；报告如何标注“不可比”的配置差异。
10. **迭代与防过拟合**：30 题是否全部用于日常调参；是否保留固定验收子集；后续扩充到多少题、如何避免评测题泄漏进生成模型的提示或示例。

## 参考来源

[1] Shahul Es, Jithin James, Luis Espinosa-Anke, Steven Schockaert. *RAGAS: Automated Evaluation of Retrieval Augmented Generation*. arXiv:2309.15217. https://arxiv.org/abs/2309.15217 。访问日期：2026-12-23。
[2] Ragas Docs. *List of available metrics*（含 Faithfulness、Context Precision、Context Recall、Factual Correctness 等）. https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/ 。访问日期：2026-12-23。
[3] Jon Saad-Falcon, Omar Khattab, Christopher Potts, Matei Zaharia. *ARES: An Automated Evaluation Framework for Retrieval-Augmented Generation Systems*. arXiv:2311.09476（NAACL 2024）. https://arxiv.org/abs/2311.09476 。访问日期：2026-12-23。
[4] Robert Friel, Masha Belyi, Atindriyo Sanyal. *RAGBench: Explainable Benchmark for Retrieval-Augmented Generation Systems*. arXiv:2407.11005. https://arxiv.org/abs/2407.11005 。访问日期：2026-12-23。
[5] Dongyu Ru, et al. *RAGChecker: A Fine-grained Framework for Diagnosing Retrieval-Augmented Generation*. arXiv:2408.08067. https://arxiv.org/abs/2408.08067 。访问日期：2026-12-23。
[6] TruLens. *RAG Triad*（Context Relevance、Groundedness、Answer Relevance）. https://www.trulens.org/getting_started/core_concepts/rag_triad/ 。访问日期：2026-12-23。
[7] Tianyu Gao, Howard Yen, Jiatong Yu, Danqi Chen. *Enabling Large Language Models to Generate Text with Citations*（ALCE）. arXiv:2305.14627（EMNLP 2023）. https://arxiv.org/abs/2305.14627 。访问日期：2026-12-23。
[8] Jiawei Chen, Hongyu Lin, Xianpei Han, Le Sun. *Benchmarking Large Language Models in Retrieval-Augmented Generation*（RGB）. arXiv:2309.01431（AAAI 2024）. https://arxiv.org/abs/2309.01431 。访问日期：2026-12-23。
[9] Xiao Yang, et al. *CRAG -- Comprehensive RAG Benchmark*. arXiv:2406.04744（NeurIPS 2024 Datasets and Benchmarks Track）. https://arxiv.org/abs/2406.04744 。访问日期：2026-12-23。
[10] facebookresearch. *CRAG: Comprehensive benchmark for RAG*（官方仓库，含 perfect/acceptable/missing/incorrect 评分说明）. https://github.com/facebookresearch/CRAG 。访问日期：2026-12-23。
[11] Yixuan Tang, Yi Yang. *MultiHop-RAG: Benchmarking Retrieval-Augmented Generation for Multi-Hop Queries*. arXiv:2401.15391. https://arxiv.org/abs/2401.15391 。访问日期：2026-12-23。
[12] Yuanjie Lyu, et al. *CRUD-RAG: A Comprehensive Chinese Benchmark for Retrieval-Augmented Generation of Large Language Models*. arXiv:2401.17043. https://arxiv.org/abs/2401.17043 。访问日期：2026-12-23。
[13] Nandan Thakur, Nils Reimers, Andreas Rücklé, Abhishek Srivastava, Iryna Gurevych. *BEIR: A Heterogenous Benchmark for Zero-shot Evaluation of Information Retrieval Models*. arXiv:2104.08663（NeurIPS 2021）. https://arxiv.org/abs/2104.08663 。访问日期：2026-12-23。
[14] Fabio Petroni, et al. *KILT: a Benchmark for Knowledge Intensive Language Tasks*. arXiv:2009.02252（NAACL 2021）. https://arxiv.org/abs/2009.02252 。访问日期：2026-12-23。
[15] Lianmin Zheng, et al. *Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena*. arXiv:2306.05685（NeurIPS 2023 Datasets and Benchmarks Track）. https://arxiv.org/abs/2306.05685 。访问日期：2026-12-23。
[16] Peiyi Wang, et al. *Large Language Models are not Fair Evaluators*. arXiv:2305.17926. https://arxiv.org/abs/2305.17926 。访问日期：2026-12-23。
[17] Arjun Panickssery, Samuel R. Bowman, Shi Feng. *LLM Evaluators Recognize and Favor Their Own Generations*. arXiv:2404.13076. https://arxiv.org/abs/2404.13076 。访问日期：2026-12-23。
[18] Yang Liu, Dan Iter, Yichong Xu, Shuohang Wang, Ruochen Xu, Chenguang Zhu. *G-Eval: NLG Evaluation using GPT-4 with Better Human Alignment*. arXiv:2303.16634. https://arxiv.org/abs/2303.16634 。访问日期：2026-12-23。
