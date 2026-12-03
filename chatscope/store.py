"""索引落盘：sqlite3 标准库实现向量存储 + index.meta 元信息。

目录布局（index_dir 整个被 .gitignore 覆盖，视同语料衍生物）：
    index_dir/
        index.meta    JSON：格式版本、索引指纹、embedding/chunking 参数
        vectors.db    sqlite3：chunk 文本 + 向量 BLOB（array('f') 序列化）

索引指纹 = sha256(模型名 + 维度 + chunking 参数)。任一变化必须重建索引，
旧索引静默给出错误答案，比直接报错糟糕得多 —— 所以这里选择明确报错。

sqlite-vec 加速路径（pip install chatscope[fast]）留给后续增强：
接口已经按"向量检索可替换"设计，本地纯 Python 扫描是参考实现。
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from array import array
from datetime import datetime, timezone
from pathlib import Path

from .chunking import Chunk, ChunkConfig
from .errors import ChatScopeError, IndexFingerprintMismatch, IndexFormatError

# 换 embedding 模型 / 维度 / chunking 参数时，必须 bump 这个版本
INDEX_FORMAT_VERSION = 1

META_FILE = "index.meta"
DB_FILE = "vectors.db"

_SCHEMA = """
CREATE TABLE chunks (
    chunk_id   TEXT PRIMARY KEY,
    conv_id    TEXT NOT NULL,
    conv_name  TEXT NOT NULL,
    start_ts   INTEGER NOT NULL,
    end_ts     INTEGER NOT NULL,
    text       TEXT NOT NULL,
    messages   TEXT NOT NULL,
    vector     BLOB NOT NULL
)
"""


def compute_fingerprint(embedder_name: str, dim: int, chunk_config: ChunkConfig) -> str:
    """索引指纹：模型名 + 维度 + chunking 参数的哈希。"""
    payload = json.dumps(
        {
            "embedder": embedder_name,
            "dim": dim,
            "chunking": chunk_config.to_dict(),
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


class IndexStore:
    """一个已打开的索引。通过 create / open 两个入口拿到实例。"""

    def __init__(self, index_dir: Path, meta: dict, conn: sqlite3.Connection):
        self.index_dir = index_dir
        self.meta = meta
        self._conn = conn

    # ---------- 打开与创建 ----------

    @classmethod
    def create(
        cls,
        index_dir: str | Path,
        embedder,
        chunk_config: ChunkConfig | None = None,
        *,
        rebuild: bool = False,
    ) -> IndexStore:
        """新建索引。已存在时默认报错，rebuild=True 显式覆盖旧索引。"""
        index_dir = Path(index_dir)
        chunk_config = chunk_config or ChunkConfig()
        meta_path = index_dir / META_FILE
        db_path = index_dir / DB_FILE
        if meta_path.exists() or db_path.exists():
            if not rebuild:
                raise ChatScopeError(
                    f"{index_dir} 已存在索引。确认要覆盖请用 rebuild=True（旧索引将被删除）"
                )
            meta_path.unlink(missing_ok=True)
            db_path.unlink(missing_ok=True)
        index_dir.mkdir(parents=True, exist_ok=True)

        meta = {
            "format_version": INDEX_FORMAT_VERSION,
            "index_fingerprint": compute_fingerprint(embedder.name, embedder.dim, chunk_config),
            "embedder": {"name": embedder.name, "dim": embedder.dim},
            "chunking": chunk_config.to_dict(),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "chunk_count": 0,
        }
        conn = sqlite3.connect(str(db_path))
        conn.execute(_SCHEMA)
        conn.commit()
        _write_meta(meta_path, meta)
        return cls(index_dir, meta, conn)

    @classmethod
    def open(
        cls,
        index_dir: str | Path,
        embedder,
        chunk_config: ChunkConfig | None = None,
    ) -> IndexStore:
        """打开已有索引，严格校验格式版本与指纹，不静默兼容。"""
        index_dir = Path(index_dir)
        meta = _read_meta(index_dir / META_FILE)
        _check_format_version(meta, index_dir)

        # 完整性自检：落盘的指纹必须能由落盘参数复算出来，
        # 对不上说明 meta 被篡改或写坏，继续用下去结果不可信
        meta_embedder = meta.get("embedder", {})
        meta_chunking = ChunkConfig.from_dict(meta["chunking"])
        recomputed = compute_fingerprint(
            meta_embedder.get("name"), meta_embedder.get("dim"), meta_chunking
        )
        if meta.get("index_fingerprint") != recomputed:
            raise IndexFingerprintMismatch(
                "index.meta 校验失败：指纹与落盘的 embedder/chunking 参数不一致，"
                "元信息可能被篡改或写坏，请重建索引。"
            )

        if chunk_config is None:
            # 查询侧没有显式 chunking 配置时，用 meta 里落盘的参数参与校验：
            # 这样仍能抓出"换了 embedding 模型/维度"这类运行侧变化
            chunk_config = ChunkConfig.from_dict(meta["chunking"])
        expected = compute_fingerprint(embedder.name, embedder.dim, chunk_config)
        if meta.get("index_fingerprint") != expected:
            raise IndexFingerprintMismatch(
                f"索引指纹不匹配：索引由 {meta.get('embedder')} + {meta.get('chunking')} 建立，"
                f"当前运行配置为 {{'name': {embedder.name!r}, 'dim': {embedder.dim}}} + "
                f"{chunk_config.to_dict()}。请重建索引，不要混用。"
            )
        conn = sqlite3.connect(str(index_dir / DB_FILE))
        return cls(index_dir, meta, conn)

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> IndexStore:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ---------- 写入 ----------

    def add_chunks(self, chunks: list[Chunk], vectors: list[list[float]]) -> int:
        if len(chunks) != len(vectors):
            raise ValueError("chunks 与 vectors 数量不一致")
        rows = []
        for chunk, vec in zip(chunks, vectors, strict=True):
            blob = array("f", vec).tobytes()
            messages_json = json.dumps(
                [
                    {
                        "id": m.id,
                        "sender": m.sender,
                        "timestamp": m.timestamp,
                        "text": m.text,
                    }
                    for m in chunk.messages
                ],
                ensure_ascii=False,
            )
            rows.append(
                (
                    chunk.chunk_id,
                    chunk.conv_id,
                    chunk.conv_name,
                    chunk.start_ts,
                    chunk.end_ts,
                    chunk.text,
                    messages_json,
                    blob,
                )
            )
        self._conn.executemany(
            "INSERT OR REPLACE INTO chunks VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows
        )
        self._conn.commit()
        self.meta["chunk_count"] = self.count()
        _write_meta(self.index_dir / META_FILE, self.meta)
        return len(rows)

    # ---------- 读取与检索 ----------

    def count(self) -> int:
        (n,) = self._conn.execute("SELECT COUNT(*) FROM chunks").fetchone()
        return int(n)

    def get_chunks(self, chunk_ids: list[str]) -> dict[str, dict]:
        """按 ID 批量取 chunk，返回 {chunk_id: 行dict}。"""
        if not chunk_ids:
            return {}
        placeholders = ",".join("?" for _ in chunk_ids)
        cursor = self._conn.execute(
            "SELECT chunk_id, conv_id, conv_name, start_ts, end_ts, text, messages "
            f"FROM chunks WHERE chunk_id IN ({placeholders})",
            chunk_ids,
        )
        result = {}
        for row in cursor.fetchall():
            result[row[0]] = {
                "chunk_id": row[0],
                "conv_id": row[1],
                "conv_name": row[2],
                "start_ts": row[3],
                "end_ts": row[4],
                "text": row[5],
                "messages": json.loads(row[6]),
            }
        return result

    def search(self, query_vec: list[float], top_k: int = 10) -> list[tuple[str, float]]:
        """纯 Python 全量扫描余弦相似度 top-k。

        向量已 L2 归一化，余弦 = 点积；只遍历查询向量的非零维度，
        哈希 embedding 的查询向量是稀疏的，能省掉大部分乘加。
        数据量大时换 sqlite-vec 路径，这里保持零依赖参考实现。
        """
        qnz = [(i, v) for i, v in enumerate(query_vec) if v != 0.0]
        if not qnz or top_k <= 0:
            return []
        scores: list[tuple[float, str]] = []
        cursor = self._conn.execute("SELECT chunk_id, vector FROM chunks")
        for chunk_id, blob in cursor:
            vec = array("f")
            vec.frombytes(blob)
            # 归一化向量的点积用普通 sum 就够：维度只有几百，
            # fsum 的精确求值在这里换来的精度收益远不抵它的开销
            dot = sum([vec[i] * v for i, v in qnz])
            scores.append((dot, chunk_id))
        scores.sort(key=lambda item: (-item[0], item[1]))
        return [(cid, score) for score, cid in scores[:top_k]]


def _write_meta(meta_path: Path, meta: dict) -> None:
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


def _read_meta(meta_path: Path) -> dict:
    if not meta_path.exists():
        raise IndexFormatError(
            f"缺少 {meta_path.name}：这不是一个完整的 ChatScope 索引目录，或索引来自过老的版本"
        )
    try:
        return json.loads(meta_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise IndexFormatError(f"{meta_path.name} 损坏，无法解析，请重建索引") from exc


def _check_format_version(meta: dict, index_dir: Path) -> None:
    version = meta.get("format_version")
    if version != INDEX_FORMAT_VERSION:
        raise IndexFormatError(
            f"索引格式版本不兼容：{index_dir} 里的索引版本为 {version!r}，"
            f"当前代码要求 {INDEX_FORMAT_VERSION}。旧索引不会静默兼容，请重建索引。"
        )
