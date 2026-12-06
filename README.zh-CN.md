[English](README.md) | **简体中文**

# ChatScope · 聊天记录语义搜索

把导出的聊天记录建成本地语义索引，用自然语言搜索。**单机自用工具：embedding 在本机
推理，索引在本机磁盘，语料不出本机**——默认实现零第三方依赖、零网络调用；可选的
fastembed 增强路径也只在首次运行时把模型下载到本机缓存，之后完全离线。

## 安装

```bash
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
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

## 隐私说明（与实现一致）

- **语料不出本机**：默认 hashing 实现不发起任何网络请求；fastembed 首次使用会联网
  下载模型，这是明确的联网行为，但只下载模型权重，聊天语料与查询文本仍只在本机处理，
  不上传到模型服务。测试护栏（`tests/_bootstrap.py`）默认无条件禁止一切真实网络调用，
  即使环境里配了 Key。真实 fastembed 集成测试也必须显式设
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
python -m unittest discover -s tests -v     # 与 CI 完全一致的跑法
python -m ruff check .
python -m ruff format --check .
```

- 测试语料全是编造的（`tests/fixtures/`，小明/小红/摸鱼群风格），真实语料和它的
  衍生物都不得入库。
- `tests/fixtures/retrieval_gold.json` 是检索质量基线：改动 chunking / embedding /
  召回 / rerank 任一环节，`test_retrieval_quality.py` 的 Recall@10 不得下降。
- 基准：`python -m tools.benchmark --messages 100000 --queries 20`（编造数据）。
  性能底线：CI 基准机（4 核 CPU）10 万条冷启动建索引 < 10 分钟，
  单次检索 P95 < 300ms（指 fast 增强路径；纯标准库参考路径以功能正确为先）。

## 目录结构

```
chatscope/      核心包：parser / chunking / embedding / store / retrieval / cli / web
tests/          测试与护栏（_bootstrap.py）+ 编造 fixtures
tools/          make_fixture_data.py（编造数据生成器）、benchmark.py（基准）
```

## 参与开发

见 [CONTRIBUTING.md](CONTRIBUTING.md)。
安全漏洞请走私密渠道，见 [SECURITY.md](SECURITY.md)。

## License

本项目采用 [MIT License](LICENSE)。Copyright © 2026 katsoa-lunta。
