"""基准测试（小规模编造语料）。

完整的 10 万条基准由 tools/benchmark.py 手工/CI 触发；这里用小规模语料
守住"功能正确 + 耗时不离谱"的底线。阈值放得很宽，CI 慢机也不该误伤；
真正的性能门禁看 CI 基准机的全量跑分。
"""

import _bootstrap  # noqa: F401  测试护栏：隔离数据目录 + 禁网

import tempfile
import unittest

from tools.benchmark import run_benchmark

MESSAGE_COUNT = 1500
QUERY_COUNT = 8
BUILD_LIMIT_SECONDS = 60.0  # 小规模冷启动建索引上限（含安全余量）
P95_LIMIT_SECONDS = 5.0  # 单次检索 P95 上限（含安全余量）


class TestBenchmark(unittest.TestCase):
    def test_small_scale_benchmark(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run_benchmark(MESSAGE_COUNT, QUERY_COUNT, tmp)
        self.assertEqual(result["message_count"], MESSAGE_COUNT)
        self.assertGreater(result["chunk_count"], 0)
        self.assertGreater(result["hits_total"], 0)
        self.assertLess(result["build_seconds"], BUILD_LIMIT_SECONDS)
        self.assertLess(result["p95_query_seconds"], P95_LIMIT_SECONDS)


if __name__ == "__main__":
    unittest.main()
