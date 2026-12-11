# 更新日志

本项目遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [0.6.0] - 2026-12-11

### Added
- CLI 新增 `--model` 全局参数：fastembed 路径下可指定当前 fastembed 版本支持的任意模型（默认仍为 `BAAI/bge-small-zh-v1.5`）。更换模型会改变索引指纹，需配合 `--rebuild` 重建索引。

### Removed
- 移除与「通用聊天记录导出文件的语义搜索」核心定位不符的实验性数据源适配代码，收敛项目边界；标准 `build --export` / `ingest-chatlog` / `query` 流程不受影响。

### Verified
- 离线套件 78 项：77 项通过，1 个真实模型联网测试按默认设置跳过（Python 3.12 / 3.14 各跑一遍）。
- `python -S` 纯标准库路径 build / query 冒烟通过。

## [0.3.0] - 2026-12-09

### Added
- 新增 `chatscope/connectors/chatlog.py`：对接 chatlog v0.0.30 文档中的 `GET /api/v1/chatlog`，支持 `base_url`、日期/日期范围、`talker`、`limit/offset` 分页。
- 新增 `chatscope ingest-chatlog` 子命令，chatlog 消息复用现有 chunking → embedding → SQLite 索引管线。
- 新增真实回环 `http.server` mock 测试：字段映射、过滤参数、分页、请求间隔、429 重试、连接失败、非法响应、重定向拒绝及端到端 CLI 索引搜索。

### Privacy
- connector 只接受 `http://127.0.0.1` / `http://localhost`，并将 `localhost` 归一化为数字回环地址；拒绝远程地址、非 HTTP scheme、凭据与非根路径。
- 禁用环境代理和 HTTP 重定向，避免本地聊天内容被转发到非回环地址。
- 测试禁网护栏新增显式 `loopback_only()` 上下文，仅为 mock 放行回环 socket，远程地址仍然 fail closed。

### Compatibility notes
- 按 chatlog v0.0.30 文档与示例适配：响应假设为 JSON 数组（另接受 `{"messages": [...]}` 包装），消息字段为 `seq/time/talker/talkerName/sender/senderName/isSelf/content`。
- chatlog 上游仓库已于 2025-10-20 移除内容；本版本只做了回环 mock 验证，未与真实 chatlog 服务联调。
- 默认离线测试 78 项全部通过检查（77 passed，1 个真实 FastEmbed 联网集成测试按设计 skipped）；`ruff check` / `ruff format --check` 通过。

## [0.2.0] - 未发布

### 新增
- 完整接入 fastembed 真实语义向量：默认使用 `BAAI/bge-small-zh-v1.5`，
  ONNX Runtime 纯 CPU 推理，首次实际计算向量时下载模型到
  `~/.cache/chatscope/models/`，之后可离线使用；模型权重不进仓库。
- CLI 与本地 Web 新增 `--embedder hashing|fastembed`，默认仍为离线零依赖的
  `hashing`；fastembed 模型按需加载，同一 Web 进程复用 ONNX 会话。
- fastembed 使用完整模型 ID 与模型清单中的真实维度计算索引指纹；与 hashing
  索引双向拒绝混用，并校验模型返回的向量数量、维度。
- 新增 embedder 选择、模型缓存路径、指纹隔离的离线测试，以及显式设置
  `CHATSCOPE_TESTS_ALLOW_NETWORK=1` 才运行的真实 fastembed 集成测试。

## [0.1.0] - 未发布

### 新增
- 聊天导出 JSON 解析与消息建模（`chatscope/parser.py`），编造格式见 README。
- chunking：按会话 + 时间窗 / 最大消息数切分（`chatscope/chunking.py`）。
- embedding 接口与本地确定性实现：384 维特征哈希（`HashingEmbedder`），
  纯标准库、离线、跨进程稳定；预留 fastembed 可选增强路径（`pip install chatscope[fast]`）。
- 索引落盘：sqlite3 标准库实现向量存储；`index.meta` 记录 `INDEX_FORMAT_VERSION`
  与 `index_fingerprint`（模型名 + 维度 + chunking 参数哈希），指纹不匹配或
  格式版本不符时明确报错，不静默兼容。
- 检索管线：向量余弦 top-k 召回 + 关键词重叠 rerank。
- 命令行入口 `chatscope build / query` 与极简本地 Web 界面（仅绑定 127.0.0.1）。
- 编造数据生成器 `tools/make_fixture_data.py` 与基准脚本 `tools/benchmark.py`。
- 测试：检索质量基线（Recall@10 门禁）、指纹隔离、格式版本处置、
  隐私护栏（网络禁用、日志脱敏、数据目录隔离）、基准与 CLI 回归用例。
