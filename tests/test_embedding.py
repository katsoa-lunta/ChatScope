import _bootstrap  # noqa: F401  测试护栏：隔离数据目录 + 禁网

import math
import unittest

from chatscope.embedding import DEFAULT_DIM, HashingEmbedder, cosine, tokenize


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


if __name__ == "__main__":
    unittest.main()
