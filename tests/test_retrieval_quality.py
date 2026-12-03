"""检索质量基线（项目特有门禁）。

tests/fixtures/retrieval_gold.json = 编造语料 + 人工标注答案。
改动 chunking / embedding / 召回 / rerank 任一环节，Recall@10 不得下降。
有意的算法变更导致指标变化时，更新 baseline_recall_at10 并在 PR 贴前后对比。
"""

import _bootstrap  # noqa: F401  测试护栏：隔离数据目录 + 禁网

import json
import tempfile
import unittest
from pathlib import Path

from chatscope.chunking import ChunkConfig, chunk_messages
from chatscope.embedding import HashingEmbedder
from chatscope.parser import parse_export
from chatscope.retrieval import search
from chatscope.store import IndexStore

GOLD = Path(__file__).parent / "fixtures" / "retrieval_gold.json"


def recall_at_10(hits: list[dict], relevant_ids: list[str]) -> float:
    """把 top-10 chunk 按名次展开成消息序列，取前 10 条消息算召回。"""
    retrieved: list[str] = []
    for hit in hits:
        for msg in hit["messages"]:
            if msg["id"] not in retrieved:
                retrieved.append(msg["id"])
    top10 = set(retrieved[:10])
    relevant = set(relevant_ids)
    return len(top10 & relevant) / max(1, len(relevant))


class TestRetrievalQuality(unittest.TestCase):
    def test_recall_at_10_not_regressed(self):
        gold = json.loads(GOLD.read_text(encoding="utf-8"))
        config = ChunkConfig.from_dict(gold["chunk_config"])
        messages = parse_export(
            {"conversation": gold["conversation"], "messages": gold["messages"]}
        )
        embedder = HashingEmbedder()
        chunks = chunk_messages(messages, config)

        with tempfile.TemporaryDirectory() as tmp:
            with IndexStore.create(Path(tmp) / "index", embedder, config) as store:
                store.add_chunks(chunks, embedder.embed([c.text for c in chunks]))
                recalls = []
                for q in gold["queries"]:
                    hits = search(store, embedder, q["query"], top_k=10)
                    recalls.append(recall_at_10(hits, q["relevant_message_ids"]))
        avg_recall = sum(recalls) / len(recalls)
        baseline = gold["baseline_recall_at10"]
        self.assertGreaterEqual(
            avg_recall,
            baseline,
            f"Recall@10 从基线 {baseline} 下降到 {avg_recall:.4f}。"
            "如是有意的算法变更，请更新 baseline 并在 PR 里贴前后对比表。",
        )


if __name__ == "__main__":
    unittest.main()
