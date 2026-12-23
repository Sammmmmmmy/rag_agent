# 客服团队内部知识库问答工具

## 项目背景

客服团队每天需要回复大量售前、售后客户的疑问与操作咨询。目前缺少一个随处可调用、操作便捷的知识库，导致查询资料耗时、回答口径不统一。

本项目是一个本地可运行的客服知识库问答 Demo：文档入库后，系统以有界 Agentic RAG 的方式检索、生成最终答案，再做一次独立最终审核，并输出可回到检索原文的可信回答。

## 项目目标

- 支持客服团队成员随时调用、便捷操作的知识库问答。
- 回答内容能够定位到知识库中的原始文档与本次检索命中的 chunk。
- 在知识库中查不到依据时，明确回答“不知道”，不编造信息。

## 核心约束

1. **必须带出处**：每个事实性陈述都要有可校验的原文引用，支持人工回溯。
2. **检索不到就明确说不知道**：不凭模型自身知识或猜测补充答案。
3. **可操作、易使用**：面向一线客服的日常工作场景，降低使用门槛。

## 项目范围与当前状态

- **形态**：内部 Web Demo，无登录、无角色权限，只绑定本机。
- **知识库**：支持 `.md` 和 `.zip`（读取 zip 内 `.md`）导入，同名冲突先确认再替换；不提供在线编辑。
- **问答**：中文单轮；回答带引用，可打开原文定位；没有可靠依据时明确拒答；不提供问答历史列表。
- **Trace**：每次问答的检索、最终回答、引用校验、最终审核、过滤、模型/提示版本、耗时和 token 留痕；只读、不自动清理、可导出单条 JSON。
- **评测**：30 题自建评测集、2 次基线、门禁相关 judge 3 次投票、单人复核工作表。
- **本期交付**：M1-M4 的代码与演示资产已实现；真实 API 自动基线已执行并通过硬门禁；人工复核已完成并通过，测试集 Q04 有一处评分 rubric 过指定。

## 已实现能力

- 有界检索 Agent：单次问答最多 3 次有效 `search_kb`、最多 5 次工具调用尝试，超限不再执行。
- 混合检索：智谱 Embedding-3 + BM25 + RRF + 智谱 rerank；rerank 失败时回退到 RRF 并记录 `rerank_error`；rerank 排序优化调研见 [docs/research/rerank-optimization.md](docs/research/rerank-optimization.md)。
- Agent 自主检索 → 同一 Agent 基于全部检索命中生成最终答案 → 确定性引用校验 → 一次独立最终审核 → 最终展示。
- 最终答案的每条 item 必须引用本次真实检索命中；引用粒度为检索 hit/chunk，一个 chunk 只有一个引用编号，引用原文就是该 chunk 原文。独立最终审核逐条检查支持性、问题相关性和整体充足度；无可靠内容时输出“不知道”。
- SQLite WAL + 进程内 NumPy 索引；文档替换/删除在同一事务中完成并重建索引。
- 完整 Trace、单条导出、离线评测 harness 与复核 CSV。
- React Web 界面：知识库管理、同名冲突确认、文档 Markdown 阅读与引用高亮、问答、轨迹列表与详情；视觉采用智谱 BigModel 控制台风格的浅色企业工作台（白色侧栏、蓝色主色、蓝色渐变首屏、圆角白色卡片）。

## 目录

```text
backend/
  app/
    main.py / application.py / container.py / config.py / db.py
    api/                  # FastAPI 路由
    services/             # 检索、Agent、最终审核、引用、Trace、入库
    eval*/                # 离线评测 schema、指标、judge、runner
    prompts/              # 问答与校验提示
    eval_prompts/         # 离线 judge 提示
  tests/                  # pytest，外部 API 全部使用桩
  pyproject.toml
frontend/
  src/                    # React + TypeScript
  package.json / pnpm-lock.yaml
  vite.config.ts
data/
  demo_docs/              # 10 篇虚构的演示 Markdown
  eval/rag_eval_set.yaml  # 30 题评测集
  runtime/                # 本地数据库、评测输出、预览截图（不纳入版本追踪）
scripts/
  seed_demo.py
  run_eval.py
docs/                     # 范围、需求、技术调研、技术方案
```

需求范围见 [docs/scope.md](docs/scope.md)，需求分析见 [docs/requirements.md](docs/requirements.md)，技术调研结论见 [docs/tech-research.md](docs/tech-research.md)，技术方案见 [docs/tech-design.md](docs/tech-design.md)。

## 快速开始

### 1. 环境

- Python 3.12+。
- Node.js 18.18+ 和 pnpm 8+。当前仓库固定使用 Vite 5、React 18、React Router 6；这是为了在当前 Node 18 环境可构建，不依赖 Vite 8 的 Node 20+ 要求。
- 外部服务：DeepSeek（生成/校验/离线 judge）和智谱（embedding/rerank）。

本机已验证环境：Homebrew Python 3.12.7、Node 18.20.2、pnpm 8.15.9。

> **本机 codesign 注意**：DSH 自带的 Python/Node 使用独立 Team ID 签名，加载 adhoc 签名的原生 wheel/native Node binding 时可能报 `different Team IDs` 或 `Cannot find native binding`。后端请使用 Homebrew Python 创建的 `.venv`；前端请使用 nvm/Homebrew 的 Node 18+，不要用 DSH 自带 Node 执行 Vite 构建。

### 2. 配置

```bash
cp .env.example .env
```

在 `.env` 中填写：

```dotenv
DEEPSEEK_API_KEY=...
ZHIPU_API_KEY=...
```

应用可以在没有密钥时启动并打开界面；导入文档和问答需要密钥。密钥只放在服务端环境变量中，不进入数据库、Trace 或前端。

### 3. 后端

```bash
/opt/homebrew/bin/python3.12 -m venv .venv
.venv/bin/pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -e "backend[dev]"
```

如果使用已有 `.venv`，只需执行 `pip install -e "backend[dev]"`。依赖已经安装时该命令会直接完成。

启动开发服务（只绑定本机）：

```bash
cd backend
../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 4. 前端

```bash
cd frontend
pnpm install --registry https://registry.npmmirror.com
pnpm dev
```

打开 http://127.0.0.1:5173 。Vite 会把 `/api` 代理到 `http://127.0.0.1:8000`。

演示时也可以把前端构建产物交给 FastAPI 托管：

```bash
cd frontend
pnpm build
cd ../backend
../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

打开 http://127.0.0.1:8000 。`frontend/dist/index.html` 存在时，FastAPI 会自动提供静态资源和 SPA 回退；`/docs` 是 OpenAPI 调试页。

### 5. 演示数据

```bash
.venv/bin/python scripts/seed_demo.py --reset
```

脚本会把 [data/demo_docs](data/demo_docs) 导入配置的数据库，并建立索引。也可以直接在“知识库”页面上传 `.md` 或 `.zip`。

## 页面与操作

- `/chat`：单轮提问。回答只展示最终结果和引用，不展示中间检索/校验过程；引用列表默认折叠；点击 `[n]` 或引用卡片可打开原文。
- `/kb`：文档列表、拖拽/选择上传、同名冲突确认、删除前确认。发现同名时先以 `reject` 请求返回 409，确认后才以 `replace` 重试同一批文件。
- `/kb/documents/:docId`：渲染 Markdown 原文；带 `quote` 时高亮引用片段，并在右侧显示引用原文和本次 Trace 入口。找不到时提示原文可能已变化。
- `/trace`：按时间列出的问答摘要。
- `/trace/:traceId`：只读轨迹。显示问题、最终回答、引用、Agent 检索与最终回答步骤、检索参数/结果、引用校验、最终审核、拒答/过滤原因、模型与提示版本、耗时、token 和原始事件。
- 页面不保存问答历史；刷新或新提问会替换当前问答。当前回答在页面内导航时会保留，但不会写入浏览器存储。

## 测试

后端测试全部使用假的外部客户端，不依赖真实 API：

```bash
cd backend
../.venv/bin/pytest -q
```

前端测试：

```bash
cd frontend
pnpm exec vitest run
```

当前包含：后端 32 个测试（分块、入库/检索、hit 级引用校验、问答链路、API、评测指标与 runner），前端 5 个组件测试。真实 API 功能 E2E 已完成；30 题自动基线已执行并通过硬门禁；人工复核已完成并通过。P0 raw-rerank 尝试已执行；零容忍口径下因 U07 拒答硬门禁失败，产品方已按 MVP 条件验收接受该已知限制（硬门禁豁免）。

## 离线评测

当前真实基线评测方案、阈值口径和评审检查清单见 [docs/eval-baseline-plan.md](docs/eval-baseline-plan.md)，评审输入数据见 [artifacts/eval-baseline/](artifacts/eval-baseline/)。自动基线已执行并通过硬门禁；人工复核已完成并通过。结果与复核汇总见 [artifacts/eval-baseline/results/20261223T093245Z](artifacts/eval-baseline/results/20261223T093245Z)。

```bash
.venv/bin/python scripts/run_eval.py --runs 2
```

- 使用独立评测数据库，导入 [data/demo_docs](data/demo_docs) 的 10 篇文档；不会修改应用数据库。
- 评测集为 [data/eval/rag_eval_set.yaml](data/eval/rag_eval_set.yaml)：18 道完全可回答、2 道部分可回答、5 道无相关内容、5 道相关但不足。
- 报告输出到 `data/runtime/eval/<UTC时间>/`，包含 `report.json`、`report.md`、`traces.jsonl`、每轮 `review-run-*.csv` 和评测数据库。
- 每个门禁相关 0/1 判定独立调用 3 次取多数；答案要点和 claim 支持由独立 judge 提示判定。
- 人工复核基础样本为 10 道不可回答 + 2 道部分 + 5 道分层抽取的完全可回答题，共 17 题，再叠加自动异常题。复核者只有需求方 1 人；脚本生成待填复核表，复核后运行 [scripts/summarize_review.py](scripts/summarize_review.py) 汇总并计算 judge-人工一致率/κ，口径见方案。

阈值与人工复核的执行口径见 [docs/eval-baseline-plan.md](docs/eval-baseline-plan.md) 与 [docs/tech-design.md](docs/tech-design.md) 第 8 节，复核调研见 [docs/research/rag-eval-thresholds.md](docs/research/rag-eval-thresholds.md)。

## API

所有接口前缀为 `/api`：

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| `GET` | `/api/health` | 健康检查、当前快照和片段数 |
| `GET` | `/api/documents` | 文档列表 |
| `POST` | `/api/documents/import` | `.md`/`.zip` 批量上传；`on_conflict=reject|replace` |
| `GET` | `/api/documents/{doc_id}` | 文档元数据与 Markdown 原文 |
| `DELETE` | `/api/documents/{doc_id}` | 删除文档并重建索引 |
| `POST` | `/api/qa` | 提交问题，返回最终答案对象与 `trace_id` |
| `GET` | `/api/traces` | 按时间列出 Trace 摘要 |
| `GET` | `/api/traces/{trace_id}` | 完整 Trace |
| `GET` | `/api/traces/{trace_id}/export` | 下载单条 Trace JSON |

`/api/qa` 的模型/校验服务异常不会以未经校验的答案返回：服务端会写入 `run_error` Trace，并返回 `status=error`、以“不知道”开头的最终答案对象。请求失败时前端显示错误提示，不展示伪造答案。

## 设计要点

- **有界 Agent**：同一 Agent 角色先通过 `search_kb` 自主检索，再基于全部检索命中生成最终答案；检索阶段不向用户作答，也不使用模型自身知识。
- **检索命中即引用源**：最终答案 item 直接引用稳定的 `hit_id`；一个检索 chunk 只生成一个引用编号，引用原文是该 chunk 的完整原文，不再由二次综合器重新切句。
- **确定性引用校验**：`hit_id` 必须来自本次检索；每个 item 至少有一个有效 hit；引用编号、字符区间和原文快照由系统生成。
- **独立最终审核**：一次独立 LLM 调用逐条判断 final item 是否被引用支持、是否直接回答用户问题，并判断整体充足度和冲突；未通过的内容不进入最终答案，无内容则拒答。
- **Trace 快照**：检索结果、引用和最终答案写入 Trace；文档替换/删除后，历史 Trace 仍保留当时的引用片段。
- **不引入向量数据库**：Demo 规模使用 SQLite + 进程内 NumPy 索引；切换边界与取舍见 [docs/tech-design.md](docs/tech-design.md) 第 9 节。

## 已知限制

- 本地单进程 Demo，无登录/权限、无并发与高可用保障；不要暴露到公网。
- 不支持多轮对话、在线编辑、多个知识库、图片/附件解析和生产级并发。
- 不保留问答历史列表；当前问答只存在于页面内存。
- 最终答案生成、最终审核和离线 judge 都是 DeepSeek 同源模型，存在自我偏好；30 题自造样本、2 次基线、1 名复核者，不能外推为真实客服总体性能。
- 引用粒度为检索 chunk：引用卡片展示整段命中原文，文档高亮覆盖整个 chunk，不再做句级定位。
- 引用在渲染 Markdown 中的高亮依赖文本匹配；遇到跨节点、表格或复杂 Markdown 时可能回退到引用片段侧栏和 Trace。
- 真实 API 自动基线已在本机执行并通过硬门禁；人工复核已完成并通过。软目标中 Hit@5 / nDCG@5 / MRR@5 未达阈值，按方案为诊断项。
- 本机环境注意事项见上文“codesign 注意”。

## 仓库约定

- 版本追踪范围：项目代码、演示文档、评测集、依赖声明、配置模板和本 README。
- `.agents/` 为本地辅助工具目录，不纳入版本追踪；详见 [.gitignore](.gitignore)。
- 不作为版本追踪：`.env`、`.venv/`、`node_modules/`、`frontend/dist/`、`data/runtime/`、评测输出和本地缓存。
- 评测集、评测提示与人工复核流程的变更视为新配置，必须重跑基线。
