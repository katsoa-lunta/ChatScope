# 参与开发（ChatScope · 聊天记录语义搜索）

ChatScope 是**单机自用**的本地工具：把导出的聊天记录建成语义索引，用自然语言搜索和问答。
embedding 在本机推理，索引在本机磁盘，任何"把语料送到云端换方便"的 PR 不会被接受。
欢迎 issue 与 PR——但请先读下面几条，能省掉来回。

## 红线：真实语料和它的衍生物都不得入库

仓库里只允许出现**编造的测试语料**（`tests/fixtures/` 里的"小明/小红/摸鱼群"风格）。
以下内容不要出现在提交、截图、日志粘贴或 issue/PR 正文里：

- 真实导出的聊天 JSON，以及 `index/`、`*.db`、`*.vec`、`logs/` 里的任何文件；
- 真实群名、昵称、uid、导出文件名；
- **向量索引文件本身**——embedding 可以部分反推原文片段，索引文件 = 语料的衍生物，
  按语料同等级对待；
- 由真实语料算出来的数字：消息总数、索引体积、检索耗时、命中条数。它们看起来"只是个数字"，
  但足以指纹化某一份具体导出；
- `.env`、任何 Key。

`.gitignore` 覆盖了这些**路径**，但它拦不住你手写进文档、注释、提交信息里的**数字**。自查。

## 环境

```bash
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

- 最低支持 Python 3.10，CI 跑 3.10 / 3.12 / 3.13。
- embedding 走 fastembed（ONNX Runtime，纯 CPU 可跑），首次运行自动下载到
  `~/.cache/chatscope/models/`；模型权重**不进仓库**，CI 走缓存层。
- 向量索引用 sqlite-vec，无外部服务依赖，开发环境不需要 Docker。

## 提交前请全跑一遍

```bash
python -m unittest discover -s tests -v     # 与 CI 完全一致的跑法
python -m ruff check .
python -m ruff format --check .
```

- 测试自带隔离与网络护栏（`tests/_bootstrap.py`）：数据目录指向进程独占临时目录；
  **默认禁止真实网络调用，即使环境里配了 Key**。chatlog mock 只能在显式
  `loopback_only()` 上下文中使用 `127.0.0.1` / `localhost`；该上下文仍拒绝远程地址，
  退出后恢复完全禁网。确实要联网评测时显式设 `CHATSCOPE_TESTS_ALLOW_NETWORK=1`，
  并在 PR 里说明这是有意为之。
- 数据源 connector 只允许回环地址，必须同时防住代理解析、重定向和主机名混淆；
  不得为了"方便"加入远程 API 地址。连接报错不得打印聊天正文、talker 或完整查询串。
- 新增或修改行为都要带回归用例；**隐私相关改动**（索引落盘位置、日志脱敏、缓存保留期）
  请带护栏用例，并在 PR 里说明"把修复还原后哪条用例会变红"。

## 检索质量基线（本项目的特有门禁）

`tests/fixtures/retrieval_gold.json` 是一份编造语料 + 人工标注的"应该命中哪些消息"的答案集。
改动 chunking、embedding、召回、rerank 任一环节，`test_retrieval_quality.py` 的
Recall@10 不得下降；有意的算法变更导致指标变化时，PR 里贴前后对比表（变更原因、
指标变化、为什么值得）。

## 换模型 = 换索引格式

embedding 模型名、向量维度、chunking 参数共同构成索引指纹（`index.meta` 的
`index_fingerprint`）。任一项变化必须 bump `INDEX_FORMAT_VERSION` 并处置旧索引
（重建或明确报错）——**不许"悄悄兼容"**：旧索引静默给出错误答案，比直接报错糟糕得多。
这类 PR 必须包含三样：版本号变更、旧索引处置逻辑、指纹隔离测试。

## 代码风格

- 注释写**为什么**，不写"做了什么"——调参踩过的坑留在注释里，请延续这个风格。
- 面向用户的文案（README / CHANGELOG / 页面）一律中文，且隐私表述必须与实现一致：
  "只在本地处理"这种话，只有在真的不外发时才允许写。
- 提交信息用 `type(scope): 中文摘要`（`feat` / `fix` / `docs` / `test` / `perf` / `refactor`），
  scope 建议 `embed` / `index` / `retrieval` / `rerank` / `web`。

## 性能底线

- 基准：10 万条编造消息冷启动建索引，CI 基准机（4 核 CPU）不超过 10 分钟；
  单次检索 P95 < 300ms。基准脚本在 `tools/benchmark.py`，数字写在 `tests/test_benchmark.py`。
- 正确性 PR 不允许让基准劣化超过 5%；性能 PR 必须贴基准对比。

## 发布流程

打 tag `vX.Y.Z`（必须与 `pyproject.toml` 的 version 一致）→ CI 从该 tag 跑全量单测、
构建 wheel 与 sdist、生成 SHA256SUMS 并**直接发布** Release。不手工上传附件：
附件必须能由 tag 复现。

## 安全

漏洞请走**私密通道**，不要开公开 issue——见 [`SECURITY.md`](SECURITY.md)。
尤其是"索引文件可被反推出语料片段"这一类发现，公开描述细节等于帮坏人写攻击手册。
