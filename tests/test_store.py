import _bootstrap  # noqa: F401  测试护栏：隔离数据目录 + 禁网

import tempfile
import unittest
from pathlib import Path

from chatscope.chunking import ChunkConfig, chunk_messages
from chatscope.embedding import HashingEmbedder
from chatscope.errors import ChatScopeError
from chatscope.parser import load_export
from chatscope.store import INDEX_FORMAT_VERSION, IndexStore

FIXTURE = Path(__file__).parent / "fixtures" / "sample_chat.json"


class TestStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.index_dir = Path(self.tmp.name) / "index"
        self.embedder = HashingEmbedder()
        self.config = ChunkConfig()
        self.chunks = chunk_messages(load_export(FIXTURE), self.config)

    def tearDown(self):
        self.tmp.cleanup()

    def _build(self):
        store = IndexStore.create(self.index_dir, self.embedder, self.config)
        vectors = self.embedder.embed([c.text for c in self.chunks])
        store.add_chunks(self.chunks, vectors)
        return store

    def test_create_and_reopen(self):
        with self._build() as store:
            self.assertEqual(store.count(), len(self.chunks))
            self.assertEqual(store.meta["format_version"], INDEX_FORMAT_VERSION)
            self.assertIn("index_fingerprint", store.meta)
        with IndexStore.open(self.index_dir, self.embedder) as store:
            self.assertEqual(store.count(), len(self.chunks))

    def test_create_refuses_overwrite_unless_rebuild(self):
        with self._build():
            pass
        with self.assertRaises(ChatScopeError):
            IndexStore.create(self.index_dir, self.embedder, self.config)
        with IndexStore.create(self.index_dir, self.embedder, self.config, rebuild=True) as store:
            self.assertEqual(store.count(), 0)

    def test_get_chunks_roundtrip(self):
        with self._build() as store:
            cid = self.chunks[0].chunk_id
            rows = store.get_chunks([cid])
            self.assertIn(cid, rows)
            self.assertEqual(rows[cid]["conv_name"], "摸鱼群")
            self.assertEqual(len(rows[cid]["messages"]), 7)
            self.assertEqual(rows[cid]["messages"][0]["sender"], "小明")

    def test_search_finds_relevant_chunk(self):
        with self._build() as store:
            qv = self.embedder.embed(["晚上开黑打游戏"])[0]
            results = store.search(qv, top_k=2)
            self.assertEqual(len(results), 2)
            top_cid, top_score = results[0]
            self.assertGreater(top_score, 0)
            top_row = store.get_chunks([top_cid])[top_cid]
            self.assertIn("开黑", top_row["text"])

    def test_search_empty_query_vector(self):
        with self._build() as store:
            self.assertEqual(store.search([0.0] * self.embedder.dim), [])


if __name__ == "__main__":
    unittest.main()
