# 更新日志

本项目遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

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
