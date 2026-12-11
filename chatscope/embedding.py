"""embedding 接口与本地实现。

两条实现路径：
- HashingEmbedder：纯标准库，特征哈希（feature hashing）生成固定维度向量。
  确定性、离线、零依赖，是测试与 CI 的默认路径。它本质是词面相似度，
  没有真正的语义泛化能力，适合作为可复现的基线。
- FastembedEmbedder：可选增强（pip install chatscope[fast]），真实语义模型。
  模型权重只下载到本机缓存目录（~/.cache/chatscope/models/），不进仓库。

两条路径的模型名 + 维度都会进入索引指纹，互不兼容，切换需重建索引。
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from pathlib import Path

from .errors import ChatScopeError

DEFAULT_DIM = 384
DEFAULT_FASTEMBED_MODEL = "BAAI/bge-small-zh-v1.5"

_LATIN_RE = re.compile(r"[a-zA-Z0-9]+")


def default_model_cache_dir() -> Path:
    """延迟展开 home，避免导入模块时就固定用户的缓存位置。"""
    return Path.home() / ".cache" / "chatscope" / "models"


def _is_cjk(ch: str) -> bool:
    return "一" <= ch <= "鿿"


def tokenize(text: str) -> list[str]:
    """中英混合分词：英文/数字按词，中文按单字 + 相邻二元组。

    单字保证短查询（如"猫"）有命中，二元组提供主要的区分度。
    rerank 的关键词重叠也复用这套分词，保证召回与重排口径一致。
    """
    tokens = [m.group(0) for m in _LATIN_RE.finditer(text.lower())]
    cjk = [ch for ch in text if _is_cjk(ch)]
    tokens.extend(cjk)
    tokens.extend(a + b for a, b in zip(cjk, cjk[1:], strict=False))
    return tokens


class HashingEmbedder:
    """特征哈希 embedding：把 token 哈希进固定维度向量，L2 归一化。

    用 sha256 而不是内置 hash()：后者带进程随机盐，跨进程不稳定，
    会导致同一文本两次建库得到不同向量。
    """

    name = "hashing-ngram"

    def __init__(self, dim: int = DEFAULT_DIM):
        if dim <= 0:
            raise ValueError("dim 必须为正整数")
        self.dim = dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        tf = Counter(tokenize(text))
        for tok, count in tf.items():
            digest = hashlib.sha256(tok.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:4], "little") % self.dim
            sign = 1.0 if digest[4] & 1 else -1.0
            # 次线性词频：重复刷屏的 token 不该线性放大权重
            vec[idx] += sign * (1.0 + math.log(count))
        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0:
            vec = [v / norm for v in vec]
        return vec


class FastembedEmbedder:
    """fastembed（ONNX Runtime，纯 CPU）真实语义向量。

    构造时只读取 fastembed 的模型元数据，不加载 ONNX 会话；首次真正 embed 才
    加载模型。这样查询一个指纹不符的索引时可以先明确报错，而不是先下载模型。
    """

    def __init__(
        self,
        model: str = DEFAULT_FASTEMBED_MODEL,
        cache_dir: str | Path | None = None,
    ):
        try:
            from fastembed import TextEmbedding
        except ImportError as exc:
            raise ChatScopeError(
                "无法导入 fastembed：可能尚未安装，或 ONNX Runtime 原生依赖加载失败。"
                "请先执行 pip install chatscope[fast]；若已经安装，请检查 fastembed/onnxruntime "
                "与当前 Python 版本是否兼容。默认的 HashingEmbedder 不依赖任何第三方包。"
            ) from exc

        self.model = model
        # 完整模型 ID 必须进入指纹：同一系列不同模型不能共用索引。
        self.name = f"fastembed:{model}"
        self.cache_dir = Path(cache_dir) if cache_dir is not None else default_model_cache_dir()
        self.dim = self._find_model_dim(TextEmbedding, model)
        self._text_embedding_type = TextEmbedding
        self._model = None

    @staticmethod
    def _find_model_dim(text_embedding_type, model: str) -> int:
        # 维度以 fastembed 当前版本的模型清单为准，避免换模型后指纹仍写死 512。
        for spec in text_embedding_type.list_supported_models():
            if spec.get("model") == model:
                return int(spec["dim"])
        raise ChatScopeError(
            f"当前 fastembed 版本不支持模型 {model!r}，无法确定向量维度；"
            "请升级 fastembed 或改用其支持的模型。"
        )

    def _ensure_model(self):
        if self._model is None:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            try:
                self._model = self._text_embedding_type(
                    model_name=self.model,
                    cache_dir=str(self.cache_dir),
                )
            except Exception as exc:
                raise ChatScopeError(
                    f"fastembed 模型 {self.model!r} 加载失败。首次使用需联网下载模型到 "
                    f"{self.cache_dir}；下载只获取模型权重，不上传聊天语料。"
                    "网络受限时可设置 HF_ENDPOINT=https://hf-mirror.com 后重试。"
                ) from exc
        return self._model

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors = [[float(value) for value in vec] for vec in self._ensure_model().embed(texts)]
        if len(vectors) != len(texts):
            raise ChatScopeError(
                "fastembed 返回的向量数量与输入文本数量不一致，请停止写入并重建索引。"
            )
        if any(len(vec) != self.dim for vec in vectors):
            raise ChatScopeError(
                f"fastembed 模型 {self.model!r} 返回的向量维度与元数据 {self.dim} 不一致，"
                "请停止写入并重建索引。"
            )
        return vectors


def create_embedder(
    kind: str = "hashing",
    *,
    dim: int = DEFAULT_DIM,
    model: str | None = None,
    cache_dir: str | Path | None = None,
) -> HashingEmbedder | FastembedEmbedder:
    """按用户选择创建 embedder；默认路径不导入任何可选依赖。"""
    if kind == "hashing":
        return HashingEmbedder(dim=dim)
    if kind == "fastembed":
        return FastembedEmbedder(model=model or DEFAULT_FASTEMBED_MODEL, cache_dir=cache_dir)
    raise ValueError(f"未知 embedder：{kind!r}")


def cosine(a: list[float], b: list[float]) -> float:
    """余弦相似度。输入已 L2 归一化时等价于点积，未归一化也能算。"""
    if len(a) != len(b):
        raise ValueError("向量维度不一致")
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)
