import _bootstrap  # noqa: F401  测试护栏：隔离数据目录 + 禁网

import tempfile
import unittest
from pathlib import Path

from chatscope.chunking import ChunkConfig, chunk_messages
from chatscope.embedding import HashingEmbedder
from chatscope.parser import load_export
from chatscope.retrieval import search
from chatscope.store import IndexStore

FIXTURE = Path(__file__).parent / "fixtures" / "sample_chat.json"


class TestRetrieval(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.embedder = HashingEmbedder()
        config = ChunkConfig()
        chunks = chunk_messages(load_export(FIXTURE), config)
        cls.store = IndexStore.create(
            Path(cls.tmp.name) / "index", cls.embedder, config, rebuild=True
        )
        cls.store.add_chunks(chunks, cls.embedder.embed([c.text for c in chunks]))

    @classmethod
    def tearDownClass(cls):
        cls.store.close()
        cls.tmp.cleanup()

    def test_top_hit_is_game_chunk(self):
        hits = search(self.store, self.embedder, "晚上开黑打游戏", top_k=2)
        self.assertEqual(len(hits), 2)
        self.assertIn("开黑", hits[0]["text"])
        # 命中要带回完整消息，供 CLI/Web 展示
        self.assertTrue(any(m["sender"] == "阿伟" for m in hits[0]["messages"]))

    def test_top_k_respected(self):
        hits = search(self.store, self.embedder, "摸鱼", top_k=1)
        self.assertEqual(len(hits), 1)

    def test_empty_query(self):
        self.assertEqual(search(self.store, self.embedder, "   "), [])
        self.assertEqual(search(self.store, self.embedder, "任意", top_k=0), [])

    def test_rerank_prefers_keyword_overlap(self):
        # rerank 后含"奶茶"的块应排第一；关掉 rerank 结果也不能报错
        hits = search(self.store, self.embedder, "奶茶拼单", top_k=2, rerank=True)
        self.assertIn("奶茶", hits[0]["text"])
        hits_raw = search(self.store, self.embedder, "奶茶拼单", top_k=2, rerank=False)
        self.assertTrue(hits_raw)

    def test_scores_sorted_desc(self):
        hits = search(self.store, self.embedder, "健身房年卡", top_k=2)
        self.assertGreaterEqual(hits[0]["score"], hits[1]["score"])


if __name__ == "__main__":
    unittest.main()
