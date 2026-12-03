"""embedding 接口与本地确定性实现。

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

from .errors import ChatScopeError

DEFAULT_DIM = 384

_LATIN_RE = re.compile(r"[a-zA-Z0-9]+")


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
    """可选增强：fastembed（ONNX Runtime，纯 CPU）。需要 pip install chatscope[fast]。

    首次运行会把模型下载到本机缓存目录，之后完全离线。
    """

    name = "fastembed-bge-small-zh"
    dim = 512

    def __init__(self, model: str = "BAAI/bge-small-zh-v1.5", cache_dir: str | None = None):
        try:
            from fastembed import TextEmbedding
        except ImportError as exc:
            raise ChatScopeError(
                "未安装 fastembed。需要真实语义模型时请执行：pip install chatscope[fast]；"
                "默认的 HashingEmbedder 不依赖任何第三方包。"
            ) from exc
        kwargs = {}
        if cache_dir is not None:
            kwargs["cache_dir"] = cache_dir
        self._model = TextEmbedding(model_name=model, **kwargs)

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [list(map(float, vec)) for vec in self._model.embed(texts)]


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
