"""真实 fastembed 集成测试：默认跳过，显式允许网络后才下载/加载模型。"""

import _bootstrap  # noqa: F401  测试护栏：隔离数据目录；网络由环境变量显式开启

import importlib.util
import tempfile
import unittest
from pathlib import Path

from chatscope.chunking import ChunkConfig, chunk_messages
from chatscope.embedding import FastembedEmbedder
from chatscope.parser import load_export
from chatscope.retrieval import search
from chatscope.store import IndexStore

FIXTURE = Path(__file__).parent / "fixtures" / "sample_chat.json"


@unittest.skipUnless(
    _bootstrap.network_allowed(),
    "真实 fastembed 测试需显式设置 CHATSCOPE_TESTS_ALLOW_NETWORK=1",
)
class TestFastembedIntegration(unittest.TestCase):
    def test_real_model_build_and_semantic_query(self):
        if importlib.util.find_spec("fastembed") is None:
            self.skipTest("未安装 fastembed；先执行 pip install -e .[fast]")
        # 已安装但原生依赖损坏时必须让测试变红，不能伪装成“未安装”而跳过。
        import fastembed  # noqa: F401

        embedder = FastembedEmbedder()
        config = ChunkConfig()
        chunks = chunk_messages(load_export(FIXTURE), config)
        with tempfile.TemporaryDirectory() as tmp:
            with IndexStore.create(Path(tmp) / "index", embedder, config) as store:
                vectors = embedder.embed([chunk.text for chunk in chunks])
                self.assertTrue(vectors)
                self.assertTrue(all(len(vector) == embedder.dim for vector in vectors))
                store.add_chunks(chunks, vectors)
                hits = search(store, embedder, "晚上找人组队打竞技游戏", top_k=2)

        self.assertTrue(hits)
        self.assertTrue(any("开黑" in hit["text"] for hit in hits))


if __name__ == "__main__":
    unittest.main()
