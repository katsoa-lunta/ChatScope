import _bootstrap  # noqa: F401  测试护栏：隔离数据目录 + 禁网

import math
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from chatscope.embedding import (
    DEFAULT_DIM,
    DEFAULT_FASTEMBED_MODEL,
    FastembedEmbedder,
    HashingEmbedder,
    cosine,
    create_embedder,
    tokenize,
)
from chatscope.errors import ChatScopeError


class FakeTextEmbedding:
    """不加载 ONNX 的 fastembed 替身，只验证 ChatScope 的适配逻辑。"""

    instances = []

    def __init__(self, *, model_name, cache_dir):
        self.model_name = model_name
        self.cache_dir = cache_dir
        self.dim = next(m["dim"] for m in self.list_supported_models() if m["model"] == model_name)
        type(self).instances.append(self)

    @classmethod
    def list_supported_models(cls):
        return [
            {"model": DEFAULT_FASTEMBED_MODEL, "dim": 512},
            {"model": "fake/tiny", "dim": 3},
        ]

    def embed(self, texts):
        return ([1.0] + [0.0] * (self.dim - 1) for _ in texts)


class TestTokenize(unittest.TestCase):
    def test_mixed_text(self):
        tokens = tokenize("今晚8点ABC开黑")
        self.assertIn("8", tokens)
        self.assertIn("abc", tokens)  # 英文统一小写
        self.assertIn("开黑", tokens)  # 中文二元组

    def test_cjk_unigram_present(self):
        # 单字要保留，否则"猫"这种单字查询永远命不中
        self.assertIn("猫", tokenize("猫咪"))


class TestHashingEmbedder(unittest.TestCase):
    def test_dim_and_determinism(self):
        emb = HashingEmbedder()
        v1 = emb.embed(["周末一起去爬山"])[0]
        v2 = emb.embed(["周末一起去爬山"])[0]
        self.assertEqual(len(v1), DEFAULT_DIM)
        self.assertEqual(v1, v2)  # 跨调用确定性

    def test_normalized(self):
        v = HashingEmbedder().embed(["奶茶店第二杯半价"])[0]
        self.assertAlmostEqual(math.sqrt(sum(x * x for x in v)), 1.0, places=5)

    def test_empty_text_zero_vector(self):
        v = HashingEmbedder().embed([""])[0]
        self.assertTrue(all(x == 0.0 for x in v))

    def test_similar_texts_score_higher(self):
        emb = HashingEmbedder()
        a = emb.embed(["周末一起去爬山吗"])[0]
        b = emb.embed(["周末去爬山走起"])[0]
        c = emb.embed(["加班费什么时候发"])[0]
        self.assertGreater(cosine(a, b), cosine(a, c))

    def test_identical_text_cosine_one(self):
        v = HashingEmbedder().embed(["黄焖鸡外卖"])[0]
        self.assertAlmostEqual(cosine(v, v), 1.0, places=5)

    def test_custom_dim(self):
        v = HashingEmbedder(dim=64).embed(["测试"])[0]
        self.assertEqual(len(v), 64)


class TestFastembedEmbedder(unittest.TestCase):
    def setUp(self):
        FakeTextEmbedding.instances.clear()
        fake_module = types.ModuleType("fastembed")
        fake_module.TextEmbedding = FakeTextEmbedding
        self._module_patch = patch.dict(sys.modules, {"fastembed": fake_module})
        self._module_patch.start()

    def tearDown(self):
        self._module_patch.stop()

    def test_default_identity_cache_and_lazy_load(self):
        with tempfile.TemporaryDirectory() as home:
            with patch("chatscope.embedding.Path.home", return_value=Path(home)):
                emb = FastembedEmbedder()
            expected_cache = Path(home) / ".cache" / "chatscope" / "models"
            self.assertEqual(emb.name, f"fastembed:{DEFAULT_FASTEMBED_MODEL}")
            self.assertEqual(emb.dim, 512)
            self.assertEqual(emb.cache_dir, expected_cache)
            self.assertEqual(FakeTextEmbedding.instances, [])  # 构造不应触发模型加载

            vectors = emb.embed(["周末一起去爬山"])
            self.assertEqual(len(vectors[0]), 512)
            model = FakeTextEmbedding.instances[0]
            self.assertEqual(model.model_name, DEFAULT_FASTEMBED_MODEL)
            self.assertEqual(model.cache_dir, str(expected_cache))
            self.assertTrue(expected_cache.is_dir())

    def test_model_dimension_comes_from_fastembed_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            emb = FastembedEmbedder(model="fake/tiny", cache_dir=tmp)
            self.assertEqual(emb.name, "fastembed:fake/tiny")
            self.assertEqual(emb.dim, 3)
            self.assertEqual(len(emb.embed(["测试"])[0]), 3)

    def test_empty_input_does_not_load_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            emb = FastembedEmbedder(cache_dir=tmp)
            self.assertEqual(emb.embed([]), [])
            self.assertEqual(FakeTextEmbedding.instances, [])

    def test_unsupported_model_fails_before_loading(self):
        with self.assertRaisesRegex(ChatScopeError, "无法确定向量维度"):
            FastembedEmbedder(model="fake/unsupported")
        self.assertEqual(FakeTextEmbedding.instances, [])


class TestEmbedderFactory(unittest.TestCase):
    def test_default_is_hashing_without_optional_dependency(self):
        with patch.dict(sys.modules, {"fastembed": None}):
            emb = create_embedder()
        self.assertIsInstance(emb, HashingEmbedder)
        self.assertEqual(emb.dim, DEFAULT_DIM)

    def test_missing_fastembed_has_actionable_error(self):
        with patch.dict(sys.modules, {"fastembed": None}):
            with self.assertRaisesRegex(ChatScopeError, "pip install chatscope"):
                create_embedder("fastembed")


if __name__ == "__main__":
    unittest.main()
