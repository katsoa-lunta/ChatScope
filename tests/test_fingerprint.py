"""指纹隔离测试：模型名 / 维度 / chunking 参数变化 → 指纹不同 → 拒绝混用。"""

import _bootstrap  # noqa: F401  测试护栏：隔离数据目录 + 禁网

import json
import tempfile
import unittest
from pathlib import Path

from chatscope.chunking import ChunkConfig, chunk_messages
from chatscope.embedding import DEFAULT_FASTEMBED_MODEL, HashingEmbedder
from chatscope.errors import IndexFingerprintMismatch
from chatscope.parser import load_export
from chatscope.store import META_FILE, IndexStore, compute_fingerprint

FIXTURE = Path(__file__).parent / "fixtures" / "sample_chat.json"


class FastembedIdentityEmbedder(HashingEmbedder):
    """只替换指纹身份的离线替身；真实模型适配逻辑由 test_embedding 覆盖。"""

    name = f"fastembed:{DEFAULT_FASTEMBED_MODEL}"

    def __init__(self):
        super().__init__(dim=512)


class TestFingerprint(unittest.TestCase):
    def test_same_params_same_fingerprint(self):
        a = compute_fingerprint("hashing-ngram", 384, ChunkConfig())
        b = compute_fingerprint("hashing-ngram", 384, ChunkConfig())
        self.assertEqual(a, b)

    def test_chunking_params_change_fingerprint(self):
        base = compute_fingerprint("hashing-ngram", 384, ChunkConfig(max_messages=20))
        changed = compute_fingerprint("hashing-ngram", 384, ChunkConfig(max_messages=10))
        self.assertNotEqual(base, changed)

    def test_model_and_dim_change_fingerprint(self):
        base = compute_fingerprint("hashing-ngram", 384, ChunkConfig())
        self.assertNotEqual(base, compute_fingerprint("hashing-ngram", 512, ChunkConfig()))
        self.assertNotEqual(base, compute_fingerprint("fastembed-bge-small-zh", 384, ChunkConfig()))

    def test_open_with_wrong_chunk_config_raises(self):
        embedder = HashingEmbedder()
        chunks = chunk_messages(load_export(FIXTURE), ChunkConfig())
        with tempfile.TemporaryDirectory() as tmp:
            index_dir = Path(tmp) / "index"
            with IndexStore.create(index_dir, embedder, ChunkConfig(max_messages=20)) as store:
                store.add_chunks(chunks, embedder.embed([c.text for c in chunks]))
            with self.assertRaises(IndexFingerprintMismatch):
                IndexStore.open(index_dir, embedder, ChunkConfig(max_messages=5))

    def test_open_with_wrong_embedder_dim_raises(self):
        chunks = chunk_messages(load_export(FIXTURE), ChunkConfig())
        with tempfile.TemporaryDirectory() as tmp:
            index_dir = Path(tmp) / "index"
            with IndexStore.create(index_dir, HashingEmbedder(dim=384), ChunkConfig()) as store:
                store.add_chunks(chunks, HashingEmbedder(dim=384).embed([c.text for c in chunks]))
            # meta 里落盘的是 dim=384，换 dim=512 的 embedder 打开必须报错
            with self.assertRaises(IndexFingerprintMismatch):
                IndexStore.open(index_dir, HashingEmbedder(dim=512))

    def test_hashing_and_fastembed_indexes_reject_each_other(self):
        chunks = chunk_messages(load_export(FIXTURE), ChunkConfig())
        with tempfile.TemporaryDirectory() as tmp:
            hashing_dir = Path(tmp) / "hashing"
            fastembed_dir = Path(tmp) / "fastembed"
            hashing = HashingEmbedder()
            fastembed = FastembedIdentityEmbedder()

            for index_dir, embedder in ((hashing_dir, hashing), (fastembed_dir, fastembed)):
                with IndexStore.create(index_dir, embedder, ChunkConfig()) as store:
                    store.add_chunks(chunks, embedder.embed([c.text for c in chunks]))

            with IndexStore.open(fastembed_dir, fastembed) as store:
                self.assertEqual(store.meta["embedder"]["name"], fastembed.name)
                self.assertEqual(store.meta["embedder"]["dim"], 512)

            with self.assertRaisesRegex(IndexFingerprintMismatch, "不要混用"):
                IndexStore.open(fastembed_dir, hashing)
            with self.assertRaisesRegex(IndexFingerprintMismatch, "不要混用"):
                IndexStore.open(hashing_dir, fastembed)

    def test_tampered_meta_model_name_raises(self):
        embedder = HashingEmbedder()
        chunks = chunk_messages(load_export(FIXTURE), ChunkConfig())
        with tempfile.TemporaryDirectory() as tmp:
            index_dir = Path(tmp) / "index"
            with IndexStore.create(index_dir, embedder, ChunkConfig()) as store:
                store.add_chunks(chunks, embedder.embed([c.text for c in chunks]))
            meta_path = index_dir / META_FILE
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            meta["embedder"]["name"] = "别的模型"
            # 篡改 embedder 名后指纹对不上，打开必须报错而不是静默继续
            meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(IndexFingerprintMismatch):
                IndexStore.open(index_dir, embedder)


if __name__ == "__main__":
    unittest.main()
