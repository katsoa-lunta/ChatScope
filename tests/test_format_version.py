"""索引格式版本处置：旧索引明确报错，绝不静默兼容。"""

import _bootstrap  # noqa: F401  测试护栏：隔离数据目录 + 禁网

import json
import tempfile
import unittest
from pathlib import Path

from chatscope.chunking import ChunkConfig, chunk_messages
from chatscope.embedding import HashingEmbedder
from chatscope.errors import IndexFormatError
from chatscope.parser import load_export
from chatscope.store import INDEX_FORMAT_VERSION, META_FILE, IndexStore

FIXTURE = Path(__file__).parent / "fixtures" / "sample_chat.json"


class TestFormatVersion(unittest.TestCase):
    def _build_index(self, index_dir: Path):
        embedder = HashingEmbedder()
        chunks = chunk_messages(load_export(FIXTURE), ChunkConfig())
        with IndexStore.create(index_dir, embedder, ChunkConfig()) as store:
            store.add_chunks(chunks, embedder.embed([c.text for c in chunks]))

    def _rewrite_version(self, index_dir: Path, version):
        meta_path = index_dir / META_FILE
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta["format_version"] = version
        meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")

    def test_old_version_raises_with_rebuild_hint(self):
        with tempfile.TemporaryDirectory() as tmp:
            index_dir = Path(tmp) / "index"
            self._build_index(index_dir)
            self._rewrite_version(index_dir, INDEX_FORMAT_VERSION - 1)
            with self.assertRaises(IndexFormatError) as ctx:
                IndexStore.open(index_dir, HashingEmbedder())
            self.assertIn("重建索引", str(ctx.exception))

    def test_future_version_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            index_dir = Path(tmp) / "index"
            self._build_index(index_dir)
            self._rewrite_version(index_dir, INDEX_FORMAT_VERSION + 1)
            with self.assertRaises(IndexFormatError):
                IndexStore.open(index_dir, HashingEmbedder())

    def test_missing_meta_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            index_dir = Path(tmp) / "index"
            index_dir.mkdir()
            with self.assertRaises(IndexFormatError):
                IndexStore.open(index_dir, HashingEmbedder())

    def test_corrupted_meta_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            index_dir = Path(tmp) / "index"
            self._build_index(index_dir)
            (index_dir / META_FILE).write_text("{损坏", encoding="utf-8")
            with self.assertRaises(IndexFormatError):
                IndexStore.open(index_dir, HashingEmbedder())


if __name__ == "__main__":
    unittest.main()
