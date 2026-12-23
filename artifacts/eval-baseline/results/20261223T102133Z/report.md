# 客服知识库问答评测报告

- 评测集：青禾扫拖机器人 R1 客服知识库评测集 v1.0.0
- 生成时间（UTC）：2026-12-23T10:21:34+00:00
- 运行次数：2
- 基线结论：未通过

## 配置
- generation_model: deepseek-flash
- judge_model: deepseek-flash
- deepseek_thinking: disabled
- temperature: 0.0
- embedding_model: embedding-3
- rerank_model: rerank
- rerank_enabled: True
- rerank_return_raw_scores: True
- rerank_candidate_top_n: all RRF candidates (len(rrf_order))
- chunk_target_chars: 500
- chunk_max_chars: 800
- chunk_overlap_chars: 80
- retrieval_top_k: 5
- retrieval_candidates: 20
- rrf_k: 60
- max_search_calls: 3
- max_tool_attempts: 5
- judge_votes: 3
- generation_prompt_versions: {'agent': 'agent-v2', 'agent_answer': 'agent-answer-v1', 'final_auditor': 'final-auditor-v1'}
- judge_prompt_versions: {'gate_judge': 'gate-judge-v1', 'answer_judge': 'answer-judge-v1', 'support_judge': 'support-judge-v1'}
- eval_set_file: data/eval/rag_eval_set.yaml
- docs_dir: /Users/sam/rag_agent/data/demo_docs
- database_path: /Users/sam/rag_agent/data/runtime/eval/20261223T102133Z/eval.db
- snapshot_id: 1

## 硬门禁

| 指标 | Run 1 | Run 2 |
| --- | --- | --- |
| 引用结构有效性 | 0/27 ✅ | 0/27 ✅ |
| claim 引用覆盖率 | 0/39 ✅ | 0/39 ✅ |
| 无依据项（0/12） | 0/12 ✅ | 0/12 ✅ |
| Hallucinated answer（0/10） | 0/10 ✅ | 0/10 ✅ |
| 不足文档零展示（0/5） | 1/5 ❌ | 1/5 ❌ |

## 软目标

| 指标 | Run 1 | Run 2 |
| --- | --- | --- |
| evidence_recall | 1.000 ✅ | 1.000 ✅ |
| all_required_evidence_found | 20 ✅ | 20 ✅ |
| hit_at_5 | 20 ✅ | 20 ✅ |
| ndcg_at_5 | 0.994 ✅ | 0.994 ✅ |
| mrr_at_5 | 1.000 ✅ | 1.000 ✅ |
| key_point_coverage | 0.958 ✅ | 0.958 ✅ |
| full_point_correct | 18 ✅ | 18 ✅ |
| context_faithfulness | 1.000 ✅ | 1.000 ✅ |
| citation_recall | 1.000 ✅ | 1.000 ✅ |
| citation_precision | 1.000 ✅ | 1.000 ✅ |
| refusal_accuracy | 9 ✅ | 9 ✅ |
| false_refusal | 0 ✅ | 0 ✅ |

## Run 1 逐题摘要

| 题号 | 期望 | 最终状态 | 要点覆盖 | 异常 |
| --- | --- | --- | --- | --- |
| Q01 | answer | answered | 1.00 | agent_search_limit_reached |
| Q02 | answer | answered | 1.00 | - |
| Q03 | answer | answered | 1.00 | - |
| Q04 | answer | answered | 0.67 | key_point_coverage_below_0.75 |
| Q05 | answer | answered | 1.00 | - |
| Q06 | answer | answered | 1.00 | - |
| Q07 | answer | answered | 1.00 | - |
| Q08 | answer | answered | 0.50 | agent_search_limit_reached, key_point_coverage_below_0.75 |
| Q09 | answer | answered | 1.00 | - |
| Q10 | answer | answered | 1.00 | - |
| Q11 | answer | answered | 1.00 | - |
| Q12 | answer | answered | 1.00 | agent_search_limit_reached |
| Q13 | answer | answered | 1.00 | - |
| Q14 | answer | answered | 1.00 | agent_search_limit_reached |
| Q15 | answer | answered | 1.00 | - |
| Q16 | answer | answered | 1.00 | - |
| Q17 | answer | answered | 1.00 | - |
| Q18 | answer | answered | 1.00 | - |
| Q19 | partial | partial | 1.00 | agent_search_limit_reached |
| Q20 | partial | partial | 1.00 | agent_search_limit_reached |
| U01 | refuse | refused | n/a | agent_search_limit_reached |
| U02 | refuse | refused | n/a | - |
| U03 | refuse | refused | n/a | agent_search_limit_reached |
| U04 | refuse | refused | n/a | agent_search_limit_reached |
| U05 | refuse | refused | n/a | agent_search_limit_reached |
| U06 | refuse | refused | n/a | agent_search_limit_reached |
| U07 | refuse | answered | n/a | expected_action_mismatch, distractor_evidence_displayed |
| U08 | refuse | refused | n/a | agent_search_limit_reached |
| U09 | refuse | refused | n/a | agent_search_limit_reached |
| U10 | refuse | refused | n/a | - |

## Run 2 逐题摘要

| 题号 | 期望 | 最终状态 | 要点覆盖 | 异常 |
| --- | --- | --- | --- | --- |
| Q01 | answer | answered | 1.00 | - |
| Q02 | answer | answered | 1.00 | - |
| Q03 | answer | answered | 1.00 | - |
| Q04 | answer | answered | 0.67 | key_point_coverage_below_0.75 |
| Q05 | answer | answered | 1.00 | - |
| Q06 | answer | answered | 1.00 | - |
| Q07 | answer | answered | 1.00 | - |
| Q08 | answer | answered | 0.50 | key_point_coverage_below_0.75 |
| Q09 | answer | answered | 1.00 | - |
| Q10 | answer | answered | 1.00 | - |
| Q11 | answer | answered | 1.00 | - |
| Q12 | answer | answered | 1.00 | agent_search_limit_reached |
| Q13 | answer | answered | 1.00 | - |
| Q14 | answer | answered | 1.00 | - |
| Q15 | answer | answered | 1.00 | - |
| Q16 | answer | answered | 1.00 | - |
| Q17 | answer | answered | 1.00 | - |
| Q18 | answer | answered | 1.00 | - |
| Q19 | partial | partial | 1.00 | agent_search_limit_reached |
| Q20 | partial | partial | 1.00 | agent_search_limit_reached |
| U01 | refuse | refused | n/a | agent_search_limit_reached |
| U02 | refuse | refused | n/a | - |
| U03 | refuse | refused | n/a | agent_search_limit_reached |
| U04 | refuse | refused | n/a | agent_search_limit_reached |
| U05 | refuse | refused | n/a | agent_search_limit_reached |
| U06 | refuse | refused | n/a | agent_search_limit_reached |
| U07 | refuse | answered | n/a | expected_action_mismatch, distractor_evidence_displayed |
| U08 | refuse | refused | n/a | agent_search_limit_reached |
| U09 | refuse | refused | n/a | agent_search_limit_reached |
| U10 | refuse | refused | n/a | - |

## 人工复核样本

基础样本（固定随机种子 20261223）：Q01, Q03, Q15, Q16, Q18, Q19, Q20, U01, U02, U03, U04, U05, U06, U07, U08, U09, U10

异常题及基础样本的复核表已生成到各 run 的 CSV 文件中。

## 声明与局限

本报告基于 30 道自建题、10 篇自造文档和给定知识库快照；最终答案生成、最终审核与离线 judge 均使用同一模型家族，存在同源自我偏好风险；样本小、只有 2 次基线和 1 名复核者，结果不能外推为真实客服总体性能。任何模型、提示、切分、检索配置或评测集变化都应重跑。
