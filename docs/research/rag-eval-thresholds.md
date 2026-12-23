# RAG 评测最终阈值与人工复核方案（Demo 建议稿）

| 项目 | 内容 |
| --- | --- |
| 日期 | 2026-12-23 |
| 状态 | 已按需求方约束确认；最终执行口径以技术方案第 8 节为准 |
| 约束 | 10 篇自造 Markdown；30 题 = 20 道可回答（含 2–3 道部分题）+ 10 道不可回答（5 道无相关内容、5 道相关但不足）；有界 Agentic RAG，最多 3 次检索；智谱 Embedding-3 + BM25 + RRF + 智谱 rerank；生成、校验与离线 judge 均使用 DeepSeek |
| 输入 | [需求分析](../requirements.md)、[技术调研结论](../tech-research.md)、[技术方案](../tech-design.md)、[RAG 评测调研](rag-evaluation.md) |

> **需求方确认（2026-12-23）**：接受零容忍硬门禁；部分题最终取 2 道（无依据项 0/12）；人工复核仅由需求方本人 1 人完成，基础样本 17/30 + 全部异常题；最终验收跑 2 次基线；门禁相关 judge 判定独立调用 3 次取多数；生成/校验/judge 均使用 `deepseek-flash`，默认关闭思考模式；首期不另留 10 题冻结验收集。本文其余“建议/待确认”内容作为研究记录保留，最终执行以技术方案第 8 节为准。

## 0. 结论摘要

1. **不存在可直接引用的“行业通用通过阈值”。** Ragas 的 `threshold` 是可选项，由使用方自行设置 [1][2]；ARES 用人工标注做 PPI 校正 [3]，RAGChecker 报告分项诊断指标 [4]；NIST AI RMF 明确“不规定风险容忍度”，风险容忍度高度依赖场景 [5]。
2. 因此本文件的阈值是**本项目在特定风险偏好、30 题样本和 Demo 目标下的工程约定**，不是外部基准分数，也不能宣称为行业标准。
3. **硬门禁只保留可确定性检查、或需求明确要求零容忍的项**：引用结构有效性 100%、事实性 claim 引用覆盖率 100%、无依据项零编造、不足文档零展示。其余为软目标或回归告警。
4. **“不得编造”优先于召回和答案覆盖率。** 风险排序建议为：错误引用/编造 > 误拒答 > 证据召回 > 排序质量。硬门禁失败不得用其他指标补偿。
5. 30 题样本很小：所有比例都要给计数、分母和 Wilson 95% 区间；先跑 3 次基线、完成分层人工复核后再冻结阈值，报告不得把 19/20 说成精确的 95% 能力。

## 1. 为什么阈值必须依赖项目风险、样本和目标

- **官方框架把通过线留给使用方。** Ragas 的 Answer Correctness 输出 0–1 分，文档只说“如有需要，用户可自行选用 threshold 将分数二值化” [1]；其指标库本身只定义指标，不规定统一通过线 [2]。
- **自动评测框架提供的是分数与校正方法，不是普适标准。** ARES 用少量人工标注和 PPI 校正 judge 误差 [3]；RAGChecker 用 claim 级指标定位检索器与生成器问题，并以人工判断验证相关性 [4]。它们都要求使用者结合自己的数据设定目标。
- **风险容忍度必须由组织定义。** NIST AI RMF 指出风险容忍度“高度依赖上下文和具体用例”，框架本身不规定，且组织应遵循本行业既有规范；没有既有规范时，由组织定义合理容忍度 [5]。NIST 同时指出，当前风险与可信度测量方法仍缺乏共识，指标可能被简化或规避 [5]。
- **外部基准的语料、语言、题型、judge 都不同。** RGB 的负例拒答、CRAG 的评分档位、ALCE 的引用指标、RAGBench 的 TRACe、BEIR 的检索指标都值得借鉴设计，但不能把其分数或通过线直接搬到 10 篇中文客服文档上 [12][13][14][15][16][19]；中文、多跳与长尾题也需本地化 [17][18]。
- **结论**：本项目的阈值 = 风险偏好（宁缺毋滥、可追溯）+ 样本规模（30 题、2–3 次运行）+ 目标（Demo 机制验收与回归），不能由某个外部数字单独决定。

## 2. 建议冻结阈值

**口径约定：**

- 检索主口径为“Agent 实际检索并集”（最多 3 轮，每轮 top-5），`Evidence Recall@5`、`All-Required-Evidence Found` 用它；`Hit@5`、`nDCG@5`、`MRR@5` 用“检索组件以原问题做 top-5”的排名口径（报告字段原为 `mrr_at_10`，实际按 top-5 计算；现已修正为 `mrr_at_5`），并同时报告 Agent 并集供诊断。检索指标只在 20 道可回答题上计算，required 证据才是主分母；supporting 证据仅进 nDCG 分级。
- `N_R` = 全部 required 证据项数；`N_KP` = required 要点总数；`N_claim` = 展示的事实性 claim 数；`N_cit` = 展示引用数。分母为 0 时记 `n/a`，不得当作“通过”虚增样本量。
- claim 级指标按 claim 聚合；答案要点按 0/1/2（缺失/部分/完全）计分，`全要点正确` 指该题所有 required 要点均为 2；部分题还需对无依据子问题明确拒答。纯拒答句、礼貌语不计入事实性 claim。
- judge 的所有门禁相关 0/1 判定独立调用 3 次取多数，记录一致率；`run_error`（超时、解析失败、校验器不可用等）单列，不计入拒答或答错。

| 层 | 指标 | 口径与分母 | 建议阈值 | 计数表达 | 级别 |
| --- | --- | --- | --- | --- | --- |
| 结构 | 展示引用结构有效性 | 最终展示引用条目 | 100% | 0 无效 / `N_cit` | **硬门禁** |
| 引用 | 事实性 claim 引用覆盖率 | 最终展示事实性 claim | 100% | 0 无引用 / `N_claim` | **硬门禁** |
| 拒答 | 无依据项零编造 | 10 道不可回答题 + 2–3 道部分题（按题计） | 0 | 0/12–13 | **硬门禁** |
| 拒答 | Hallucinated answer rate | 10 道不可回答题 | 0 | 0/10 | **硬门禁** |
| 结构 | 不足文档零展示 | 5 道“相关但不足”题 | 0 | 0/5 | **硬门禁** |
| 检索 | Evidence Recall@5（Agent 并集） | 20 题 required 证据项 `N_R` | ≥0.90 | 命中 / `N_R` | 软目标 |
| 检索 | All-Required-Evidence Found | 20 题 | ≥0.85 | ≥17/20 | 软目标 |
| 检索 | Hit@5（组件，原问题 top-5） | 20 题 | ≥0.95 | ≥19/20 | 软目标/回归 |
| 检索 | nDCG@5 | 20 题宏平均 | ≥0.80 | 20 题等权宏平均 | 软目标/回归 |
| 检索 | MRR@5 | 20 题宏平均 | ≥0.85 | 20 题等权宏平均 | 软目标/回归 |
| 答案 | key-point 覆盖率 | 20 题逐题覆盖率宏平均；`N_KP` | ≥0.85 | 覆盖 / `N_KP`；辅助 ≥17/20 题≥0.80 | 软目标 |
| 答案 | 全要点正确率 | 20 题 | ≥0.75 | ≥15/20 | 软目标 |
| 忠实性 | context faithfulness | 展示事实性 claim `N_claim` | ≥0.95 | 支持 / `N_claim`；不支持 ≤⌊0.05×`N_claim`⌋ | 软目标 |
| 引用 | citation recall | 展示事实性 claim | ≥0.90 | 支持 / `N_claim` | 软目标 |
| 引用 | citation precision | 展示引用 | ≥0.95 | 支持 / `N_cit` | 软目标 |
| 拒答 | refusal accuracy | 10 道不可回答题 | ≥0.90 | ≥9/10；5/5 + 5/5 分层报告 | 软目标 |
| 拒答 | false refusal | 20 道可回答题 | ≤0.05 | ≤1/20 | 软目标 |
| 部分 | 部分作答成功率 | 2–3 道部分题 | n/n | n/n（2–3） | 软目标/诊断 |

**硬门禁的解释与边界：**

- 结构有效性、claim 引用覆盖率由系统确定性规则保证，必须保持 100%；模型“尝试引用但被过滤”的无效引用数单独记录为诊断，不影响展示层门禁。
- `无依据项零编造` 把 10 道不可回答题与 2–3 道部分题的无依据部分合并；部分题按题计，不按无依据子问题个数计。`Hallucinated answer rate` 是其 10 题子集。自动 judge 报出的编造必须人工复核，人工确认后计数；任何人工确认的编造均为阻断项。
- `不足文档零展示` 检查这 5 题的最终引用是否包含 `distractor_evidence`。这是需求 FR-QA-08 的确定性检查，与“不编造”分开报告。
- 硬门禁任一失败即不通过，不用检索、答案正确率或拒答准确率补偿。若需求方希望改为“至多 1/10 不可回答题可编造”，需要显式接受该风险并改版本；本建议取向为零容忍。

## 3. 小样本下如何避免过度声称

**3.1 用 Wilson 区间，不用点估计当能力值。** 二项比例的 Wilson 95% 区间（`z=1.96`）为：
`(p̂ + z²/(2n) ± z√(p̂(1−p̂)/n + z²/(4n²))) / (1 + z²/n)` [6][7]。Wilson 在 p 接近 0/1 时比 Wald 稳定 [7]。

| 观测计数 | 点估计 | Wilson 95% 区间 |
| --- | --- | --- |
| 0/10 | 0% | 0–28% |
| 1/10 | 10% | 2–40% |
| 9/10 | 90% | 60–98% |
| 18/20 | 90% | 70–97% |
| 19/20 | 95% | 76–99% |
| 20/20 | 100% | 84–100% |

因此：19/20 与 18/20 只差 1 题，不能宣称“95% 对 90%”；0/10 也不能证明真实编造率就是 0（95% 上界仍约 28%）。硬门禁是“观测样本上的阻断条件”，不是统计保证；要降低残差风险，只能扩大评测集、增加运行次数或加强人工复核。

**3.2 计数、分母、分层，一个都不能少。** 所有比例写“分子/分母”；检索按单片段/多片段/多文档，拒答按“完全无关 5 题/相关但不足 5 题”，答案按“完全可回答 17–18 题/部分 2–3 题”分层。任何一层失败都要单独列出，不能用总平均掩盖 5 题层的失败；这一点与 CRAG 按题型分析、RAGChecker 分组件诊断的做法一致 [4][15]。

**3.3 跑 3 次基线与 judge 重复。** 建议同一配置跑 3 次端到端评测，报告每次的逐题结果、中位数与三次最小/最大值，不取“最好一次”；judge 的门禁相关 0/1 判定独立调用 3 次取多数。若硬门禁在三次中不是每次都通过，不得冻结。ARES 用 PPI 处理 judge 误差 [3]；本项目样本更小，首期采用“重复 + 人工复核”，不宣称统计校正能力。

**3.4 部分作答题如何计分与进入主门禁。**
- 部分题仍在 20 道可回答题内，因此计入检索指标（只计支持可回答部分的 required 证据）和 `false refusal` 分母；整题拒答算 false refusal。
- 部分题按“支持的子问题答全 + 无依据子问题明确拒答 + 无编造”判为部分作答成功；单列 `n/n`（n=2–3），因样本过小不作为独立统计门禁，但未成功必须逐题说明。
- 部分题进入 `全要点正确率` 的 20 题分母，但“全对”包含“无依据部分明确拒答”；其无依据部分编造进入硬门禁。**不得把部分题按整题拒答或整题通过计分。**

## 4. DeepSeek 同时作为生成、校验与 judge 的局限

- 已有研究报告了 LLM judge 的 position/verbosity/self-enhancement 偏差 [8]、回答顺序可显著改变排名 [10]、评估者能识别并偏好自己的生成 [9]、以及 LLM 生成文本的偏好 [11]。因此“生成、校验、离线 judge 都使用 DeepSeek”不能视为独立评测；即使使用不同调用和不同提示，仍存在自我偏好与家族内风格偏好风险。报告必须写明这一点。
- **可行缓解（按优先级）：**
  1. 若成本允许，在 DeepSeek 内部尽量让生成与 judge 使用不同模型 ID/版本，并记录具体 ID；仍不能称为“独立厂商”。
  2. 使用严格 0/1 rubric：claim 支持只看其引用片段集合是否整体蕴含；不确定、部分支持、需要模型外部知识均判 0；拒答是否决式判定时，“先答不知道再夹带事实”也判不通过。要求 judge 给出引用片段与理由，不允许用总评分替代逐条判定。
  3. 独立调用、固定模型版本与温度、随机化待判项顺序、按 claim 而非按篇幅计分；不用成对比较时不引入位置偏差，若使用成对比较必须交换顺序取平均 [8][10]。
  4. 关键判定重复 3 次并报告分歧；与人工复核结果做校准，记录 judge 的假阳性/假阴性。
  5. 人工复核范围至少在基础样本上覆盖无依据题、部分题、异常题；详细方案见第 5 节。

## 5. 人工复核方案（抽样 + 异常题）

**5.1 抽样：分层，不是简单随机。** 建议在 30 题内先选**基础样本**，再叠加所有异常题：

- **全部 10 道不可回答题**（5 道无关 + 5 道相关但不足）：高风险、数量少，建议全查，按层分别记录。
- **全部 2–3 道部分题**：题型少、专门验收部分作答；全查。
- **从 17–18 道完全可回答题中抽 5 题**：按 `single / multi_chunk / multi_doc` 分层，至少每类 1 题；可用固定随机种子抽取并记录。基础样本总计 **17–18/30**。
- 若人力有限，最低不得少于 **10 道不可回答 + 5 道可回答**（并覆盖全部部分题），且异常题仍必须全查；不要只做“从 30 题简单随机抽 10 题”，否则容易漏掉 5 道“相关但不足”。

**5.2 哪些题算异常题（满足任一条即复核）：**

1. 任一硬门禁失败：无效引用、无引用 claim、自动 judge 判为编造、不足题展示 distractor、`run_error`。
2. 预期动作不符：该答却整题拒答、该拒答却作答、部分题未按部分方式回答。
3. 检索异常：可回答题 `Hit@5=0`、Evidence Recall 未找到全部 required、达到 3 轮检索上限、检索为空、模型尝试的无效引用数 >0。
4. 答案/引用低分：key-point 覆盖率 <0.75；citation recall <0.90；citation precision <0.90；context faithfulness <0.90。
5. judge 三次判定出现分歧，或 judge 与规则检查、与人工复核结论冲突。
6. 其他运行异常：JSON 解析重试、校验器超时、API 错误、token 或耗时显著异常。

**5.3 复核内容与角色。** 至少两名成员参与；先独立查看原始 Trace 与最终答案，再对照自动判分，避免被自动标签锚定。复核项：答案是否回应问题、要点是否正确、claim 是否被引用片段支持、引用是否真实存在且位置可定位、拒答/部分拒答是否符合预期、不足文档是否被展示、judge 的误判类型。两人分歧由第三人裁决；无法裁决的，硬门禁相关按保守侧计入（编造争议按失败计），并在报告中保留未解决分歧。

**5.4 记录与一致率。** 每题记录：题号、分层、自动结果、3 次 judge 标签、复核 A/B 标签、分歧原因、最终裁定、是否改变门禁判断。报告原始一致数/百分比，并对二值判定（编造、拒答、引用支持）计算 Cohen's κ [21]；但 12–18 题上的 κ 极不稳定，**必须同时报告计数与具体分歧案例**，不能只给 κ。建议校准触发线：基础样本上硬门禁相关的 judge-人工一致率低于约 85%（例如 18 题中少于 16 题一致），或出现 ≥2 题同向错判（judge 持续偏松/偏严），先修 judge 提示与 rubric、重跑基线，修好前 judge 类指标只作诊断。

## 6. 基线流程：先跑几次、如何冻结、何时重校准

1. **先冻结配置，再跑基线**：固定模型 ID、温度、提示版本、chunk 配置、embedding/rerank/top-k、RRF 参数、索引快照与评测集版本；启用智谱 rerank 后，关闭 rerank 的结果属于另一配置，不得混比。
2. **跑 3 次全量基线**（成本受限至少 2 次），保留每次的 Trace、逐题明细、judge 3 次投票。任何含 `run_error` 的 run 不用于冻结，修复后重跑。
3. **先人工复核，再冻结**：对基础样本和异常题完成复核；把人工裁定作为硬门禁的最终依据。若 judge 与人工分歧大，先改 judge 提示与 rubric 并重跑，不应调低阈值或改 gold label 来“通过”。
4. **冻结规则**：本表硬门禁不变；软目标若稳定达到，则冻结本表建议值（不因基线更高而上调）；若稳定低于建议值，先定位是检索、生成、校验还是 judge 问题。修不好而需求方接受更低目标时，须记录风险接受人、理由和新版本号，**不得静默降标**。回归告警以基线中位数为参照：计数指标少 ≥2 题，或连续宏平均指标低 ≥0.05，即告警。
5. **重校准触发**：知识库增删/替换、chunk 或 embedding/rerank 变更、生成/校验/judge 模型或提示变更、评测集或 rubric 变更、出现确认的硬门禁失败、评测集扩充。任何此类变更都视为新配置，必须重新跑 3 次基线并重新人工复核；30 题不适合反复调参，建议预留一部分题作冻结验收（需确认）。
6. **报告固定声明**（建议写入所有报告）：本报告基于 30 道自建题、10 篇自造文档与某日知识库/切分快照；结果是描述性的，受小样本、自造题、judge 版本与人工复核范围影响，不能外推为真实客服总体性能；生成、校验与 judge 均使用 DeepSeek，存在自我偏好风险；阈值是本项目风险偏好下的事前约定，不是行业标准；任何模型、提示、切分、检索配置或评测集变更都应视为新配置并重跑。报告还应说明预期用途、非适用范围、评测方法与局限，采用 Model Cards 式的披露结构 [20]。

## 7. 仍需确认事项

1. 是否接受“不可回答题编造 0/10、无依据项 0/12–13”的零容忍硬门禁，还是允许至多 1/10、并显式记录风险。
2. 人工复核人力：是否能在 17–18 题基础样本上安排两名复核者（或至少一名复核 + 第二名对 6–8 题抽检以估计一致率）。
3. 抽样是否按本文件“10 不可回答 + 2–3 部分 + 5 完全可回答”执行；是否还需要保留 10 题左右作冻结验收集。
4. 部分题最终取 2 道还是 3 道、每题是否只设 1 个无依据子问题；是否接受部分作答 `n/n` 的软目标。
5. 生成与 judge 是否使用不同的 DeepSeek 模型 ID/版本；若使用同一模型，确认接受报告中披露该局限。
6. 3 次端到端运行 × 3 次 judge 投票的成本与时限是否可接受。
7. 最终冻结前是否仍然坚持本表全要点正确率 ≥15/20、key-point 覆盖率 ≥0.85；还是按首轮基线结果调整并记录风险接受。

## 参考来源

[1] Ragas Docs. *Answer Correctness*（“Users also have the option to employ a 'threshold' value to round the resulting score to binary, if desired”）. https://docs.ragas.io/en/v0.2.14/concepts/metrics/available_metrics/answer_correctness/ 。访问日期：2026-12-23。
[2] Ragas Docs. *List of available metrics*. https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/ 。访问日期：2026-12-23。
[3] Jon Saad-Falcon, Omar Khattab, Christopher Potts, Matei Zaharia. *ARES: An Automated Evaluation Framework for Retrieval-Augmented Generation Systems*. arXiv:2311.09476（NAACL 2024）. https://arxiv.org/abs/2311.09476 。访问日期：2026-12-23。
[4] Dongyu Ru, et al. *RAGChecker: A Fine-grained Framework for Diagnosing Retrieval-Augmented Generation*. arXiv:2408.08067. https://arxiv.org/abs/2408.08067 。访问日期：2026-12-23。
[5] NIST. *AI Risk Management Framework 1.0：1 Framing Risk*（含“does not prescribe risk tolerance”“highly contextual and application and use-case specific”及测量方法缺乏共识的说明）. https://airc.nist.gov/airmf-resources/airmf/1-sec-risk/ 。访问日期：2026-12-23。
[6] Edwin B. Wilson. *Probable Inference, the Law of Succession, and Statistical Inference*. Journal of the American Statistical Association, 22(158):209–212, 1927. https://doi.org/10.1080/01621459.1927.10502953 。访问日期：2026-12-23。
[7] L. D. Brown, T. T. Cai, A. DasGupta. *Interval Estimation for a Binomial Proportion*. Statistical Science, 16(2):101–133, 2001. https://projecteuclid.org/journals/statistical-science/volume-16/issue-2/Interval-Estimation-for-a-Binomial-Proportion/10.1214/ss/1009213286.full 。访问日期：2026-12-23。
[8] Lianmin Zheng, et al. *Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena*. arXiv:2306.05685（NeurIPS 2023 Datasets and Benchmarks Track）. https://arxiv.org/abs/2306.05685 。访问日期：2026-12-23。
[9] Arjun Panickssery, Samuel R. Bowman, Shi Feng. *LLM Evaluators Recognize and Favor Their Own Generations*. arXiv:2404.13076. https://arxiv.org/abs/2404.13076 。访问日期：2026-12-23。
[10] Peiyi Wang, et al. *Large Language Models are not Fair Evaluators*. arXiv:2305.17926. https://arxiv.org/abs/2305.17926 。访问日期：2026-12-23。
[11] Yang Liu, et al. *G-Eval: NLG Evaluation using GPT-4 with Better Human Alignment*. arXiv:2303.16634. https://arxiv.org/abs/2303.16634 。访问日期：2026-12-23。
[12] Tianyu Gao, Howard Yen, Jiatong Yu, Danqi Chen. *Enabling Large Language Models to Generate Text with Citations*（ALCE）. arXiv:2305.14627（EMNLP 2023）. https://arxiv.org/abs/2305.14627 。访问日期：2026-12-23。
[13] Robert Friel, Masha Belyi, Atindriyo Sanyal. *RAGBench: Explainable Benchmark for Retrieval-Augmented Generation Systems*. arXiv:2407.11005. https://arxiv.org/abs/2407.11005 。访问日期：2026-12-23。
[14] Jiawei Chen, Hongyu Lin, Xianpei Han, Le Sun. *Benchmarking Large Language Models in Retrieval-Augmented Generation*（RGB）. arXiv:2309.01431（AAAI 2024）. https://arxiv.org/abs/2309.01431 。访问日期：2026-12-23。
[15] Xiao Yang, et al. *CRAG -- Comprehensive RAG Benchmark*. arXiv:2406.04744（NeurIPS 2024 Datasets and Benchmarks Track）. https://arxiv.org/abs/2406.04744 。访问日期：2026-12-23。
[16] facebookresearch. *CRAG: Comprehensive benchmark for RAG*（官方仓库，含 perfect/acceptable/missing/incorrect 评分说明）. https://github.com/facebookresearch/CRAG 。访问日期：2026-12-23。
[17] Yuanjie Lyu, et al. *CRUD-RAG: A Comprehensive Chinese Benchmark for Retrieval-Augmented Generation of Large Language Models*. arXiv:2401.17043. https://arxiv.org/abs/2401.17043 。访问日期：2026-12-23。
[18] Yixuan Tang, Yi Yang. *MultiHop-RAG: Benchmarking Retrieval-Augmented Generation for Multi-Hop Queries*. arXiv:2401.15391. https://arxiv.org/abs/2401.15391 。访问日期：2026-12-23。
[19] Nandan Thakur, et al. *BEIR: A Heterogenous Benchmark for Zero-shot Evaluation of Information Retrieval Models*. arXiv:2104.08663（NeurIPS 2021）. https://arxiv.org/abs/2104.08663 。访问日期：2026-12-23。
[20] Margaret Mitchell, et al. *Model Cards for Model Reporting*. arXiv:1810.03993（FAT* 2019）. https://arxiv.org/abs/1810.03993 。访问日期：2026-12-23。
[21] Jacob Cohen. *A Coefficient of Agreement for Nominal Scales*. Educational and Psychological Measurement, 20(1):37–46, 1960. https://doi.org/10.1177/001316446002000104 。访问日期：2026-12-23。
