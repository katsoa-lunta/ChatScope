[English](README.md) | **简体中文**

# ChatScope · 聊天记录语义搜索

把导出的聊天记录建成本地语义索引，用自然语言搜索。**单机自用工具：embedding 在本机
推理，索引在本机磁盘，语料不出本机**——默认实现零第三方依赖、零网络调用；可选的
fastembed 增强路径也只在首次运行时把模型下载到本机缓存，之后完全离线。

## 安装

```bash
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e .
```

- 最低支持 Python 3.10（开发机用的是 3.14，CI 跑 3.10 / 3.12 / 3.13）。
- 默认安装是纯标准库路径：哈希 embedding（384 维）+ sqlite3 向量存储。
- 想要真实语义模型：`pip install -e ".[fast]"`（fastembed + sqlite-vec）。
  默认模型是 `BAAI/bge-small-zh-v1.5`（512 维，ONNX Runtime 纯 CPU 推理），
  模型权重缓存在 `~/.cache/chatscope/models/`，不进仓库。注意：换 embedding
  路径 = 换索引指纹，旧索引需重建（见下文"索引指纹"）。

## 导出格式

一个 JSON 文件对应一个会话：

```json
{
  "conversation": {"id": "g1", "name": "摸鱼群"},
  "messages": [
    {"id": "m1", "sender": "小明", "timestamp": 1718000000, "text": "晚上开黑吗"}
  ]
}
```

`timestamp` 为 Unix 秒级时间戳；消息无需预先排序。多会话就传多个文件。

## 使用

```bash
# 建索引（数据目录可用 --data-dir 或环境变量 CHATSCOPE_DATA_DIR 指定，默认 ./data）
chatscope build --export 导出A.json --export 导出B.json
# 等价：python -m chatscope.cli build --export 导出A.json

# 查询
chatscope query "周末一起去爬山的那次" --top-k 5

# 本地 Web 界面（只绑定 127.0.0.1，不对外暴露）
python -m chatscope.web --port 8765
```

### 使用 fastembed 真实语义向量

先安装可选依赖：`pip install -e ".[fast]"`。建索引和查询必须选择同一个 embedder：

```bash
# 用中文语义模型建索引；也可以继续传 --time-window / --max-messages / --rebuild
chatscope --embedder fastembed build --export 导出A.json

# 查询同一个 fastembed 索引
chatscope --embedder fastembed query "晚上组队玩游戏" --top-k 5

# Web 查询 fastembed 索引
python -m chatscope.web --embedder fastembed --port 8765
```

不传 `--embedder` 时仍使用 `hashing`，不需要安装可选依赖，也不会访问网络。
fastembed 首次真正计算向量时会联网下载模型到 `~/.cache/chatscope/models/`，之后可离线
使用；如果 Hugging Face 直连受限，可设置 `HF_ENDPOINT=https://hf-mirror.com` 后重试。
模型下载只获取权重，聊天语料和查询文本都在本机推理，不会随下载请求上传。

## Chatlog 集成

可以从本机运行的 [chatlog](https://github.com/sjzar/chatlog) HTTP 服务直接拉取消息，复用
ChatScope 现有的语义索引管线：

```text
chatlog server（回环 HTTP）→ chatscope ingest-chatlog → 分块 + embedding + SQLite → chatscope query / web
```

1. 使用你已有的 chatlog 安装完成它自己的数据准备，再启动 HTTP API。文档中的命令是
   **`chatlog server`**（不是 `serve`），默认地址为 `http://127.0.0.1:5030`。
2. 拉取消息并建索引：

   ```bash
   # 使用默认 hashing embedder 和 http://127.0.0.1:5030
   chatscope ingest-chatlog

   # 明确替换已有索引时加 --rebuild
   chatscope --embedder fastembed ingest-chatlog --rebuild
   chatscope --embedder fastembed query "周末一起去爬山的那次" --top-k 5
   ```

3. 可选：在服务端筛选日期和聊天对象，并调整本地分页请求：

   ```bash
   chatscope ingest-chatlog --base-url http://127.0.0.1:5030 \
     --time 2024-01-01~2024-12-31 --talker wxid_example \
     --page-size 100 --request-interval 0.1 --rebuild
   ```

`--time` 也接受单个 `YYYY-MM-DD`。`--time-window`、`--max-messages`、`--data-dir`、
`--embedder` 和 `--rebuild` 的行为与 `chatscope build` 完全一致。

### 接口假设与隐私边界

- **适配版本**：chatlog **v0.0.30** 的 `GET /api/v1/chatlog`，参数为 `time`、`talker`、
  `limit`、`offset`、`format=json`。预期响应是 JSON 数组，同时防御性接受
  `{"messages": [...]}`。遇到短页或空页停止分页；HTTP 429 和临时 5xx 遵循
  `Retry-After` 或进行有限重试。
- **字段映射**：`seq`（或 `id`）→ 消息 ID；`talker` → 会话 ID；`talkerName` → 会话名；
  `senderName`（缺失时回退到 `sender`）→ 发送者；`time` → Unix 时间戳；`content` →
  可搜索文本。预期 ISO-8601 时间，兼容数字秒/毫秒时间戳；不会请求媒体附件字节。
- **仅回环**：`base_url` 只接受 `http://127.0.0.1` / `http://localhost`，且会把
  `localhost` 归一化为数字 `127.0.0.1`；远程主机、非 HTTP scheme、代理、URL 凭据和
  HTTP 重定向均被拒绝，避免聊天内容被发送到非回环端点。
- **验证范围**：v0.3.0 使用真实回环 `http.server` mock 和编造的小明/小红消息测试，
  **未与真实 chatlog 安装联调**。chatlog 上游仓库目前只保留 2025-10-20 的项目移除
  通知；上述接口假设来自其 [v0.0.30 历史包文档](https://pkg.go.dev/github.com/sjzar/chatlog@v0.0.30)。
  使用前请阅读该通知并核对你本地的 chatlog 版本。

## 隐私说明（与实现一致）

- **语料不出本机**：默认 hashing 实现不发起任何网络请求；fastembed 首次使用会联网
  下载模型，这是明确的联网行为，但只下载模型权重，聊天语料与查询文本仍只在本机处理，
  不上传到模型服务。测试护栏（`tests/_bootstrap.py`）默认无条件禁止真实外部网络调用，
  即使环境里配了 Key；chatlog mock 通过显式 `loopback_only()` 上下文仅放行
  `127.0.0.1` / `localhost`，远程地址仍被拒绝。真实 fastembed 集成测试必须显式设
  `CHATSCOPE_TESTS_ALLOW_NETWORK=1` 才会运行，否则跳过。
- **索引视同语料**：embedding 可以部分反推原文片段，`index/`、`*.db`、`*.vec`、
  `logs/`、`.env` 均已被 `.gitignore` 覆盖，视同语料衍生物，一律不入库。
- **日志脱敏**：日志里只保留语料的长度与哈希指纹（`chatscope/logredact.py`），
  不落原文；原文只出现在你自己终端的查询结果里。
- **Web 界面**只绑定回环地址 127.0.0.1，没有鉴权，请勿改成对外绑定。

## 索引指纹与格式版本

embedding 模型名、向量维度、chunking 参数共同构成索引指纹（`index.meta` 的
`index_fingerprint`），另有 `INDEX_FORMAT_VERSION` 标记存储格式。fastembed 指纹使用
完整模型 ID（如 `fastembed:BAAI/bge-small-zh-v1.5`）及 fastembed 模型清单中的真实维度，
与 hashing 索引互不兼容、互不污染。用不匹配的 embedder 打开索引会**明确报错**；
如需切换，请加 `--rebuild` 重建，绝不静默兼容——静默给出错误答案比报错糟糕得多。

## 检索管线

1. **召回**：查询向量与全部 chunk 向量算余弦相似度，取 top-k×4；
2. **rerank**：叠加关键词重叠加分（权重 0.15），取最终 top-k；
3. 命中 chunk 带回完整消息列表（发送者、时间、原文）供展示。

## 开发与测试

```bash
pip install -e ".[dev]"
python -m unittest discover -s tests -v     # 与 CI 完全一致的跑法
python -m ruff check .
python -m ruff format --check .
```

- 默认离线套件共 78 项：77 项通过，1 个真实模型联网测试在未显式 opt-in 时跳过；
  不需要 API Key 或外部服务。
- 测试语料全是编造的（`tests/fixtures/`，小明/小红/摸鱼群风格），真实语料和它的
  衍生物都不得入库。
- `tests/fixtures/retrieval_gold.json` 是检索质量基线：改动 chunking / embedding /
  召回 / rerank 任一环节，`test_retrieval_quality.py` 的 Recall@10 不得下降。
- 基准：`python -m tools.benchmark --messages 100000 --queries 20`（编造数据）。
  性能底线：CI 基准机（4 核 CPU）10 万条冷启动建索引 < 10 分钟，
  单次检索 P95 < 300ms（指 fast 增强路径；纯标准库参考路径以功能正确为先）。

## 目录结构

```
chatscope/         核心包：parser / connectors / chunking / embedding / store / retrieval / cli / web
tests/             测试、回环 chatlog mock、护栏（_bootstrap.py）+ 编造 fixtures
tools/             make_fixture_data.py（编造数据生成器）、benchmark.py（基准）
```

## 参与开发

见 [CONTRIBUTING.md](CONTRIBUTING.md)。
安全漏洞请走私密渠道，见 [SECURITY.md](SECURITY.md)。

## License

本项目采用 [MIT License](LICENSE)。Copyright © 2026 katsoa-lunta。
