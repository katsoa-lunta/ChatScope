import _bootstrap  # noqa: F401  测试护栏：隔离数据目录 + 禁网

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from chatscope.cli import build_parser, main
from chatscope.embedding import HashingEmbedder

FIXTURE = Path(__file__).parent / "fixtures" / "sample_chat.json"


class TestCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data_dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_build_then_query(self):
        code, out, _ = self._run(["--data-dir", self.data_dir, "build", "--export", str(FIXTURE)])
        self.assertEqual(code, 0)
        self.assertIn("索引构建完成", out)
        self.assertIn("14 条消息", out)

        code, out, _ = self._run(
            ["--data-dir", self.data_dir, "query", "晚上开黑打游戏", "--top-k", "1"]
        )
        self.assertEqual(code, 0)
        self.assertIn("开黑", out)
        self.assertIn("阿伟", out)

    def test_build_twice_requires_rebuild(self):
        argv = ["--data-dir", self.data_dir, "build", "--export", str(FIXTURE)]
        self.assertEqual(self._run(argv)[0], 0)
        code, _, err = self._run(argv)
        self.assertEqual(code, 2)
        self.assertIn("出错", err)
        code, out, _ = self._run(argv + ["--rebuild"])
        self.assertEqual(code, 0)

    def test_query_before_build(self):
        code, _, err = self._run(["--data-dir", self.data_dir, "query", "奶茶"])
        self.assertEqual(code, 2)
        self.assertIn("无法查询", err)

    def test_query_no_hit(self):
        self._run(["--data-dir", self.data_dir, "build", "--export", str(FIXTURE)])
        code, out, _ = self._run(["--data-dir", self.data_dir, "query", "   "])
        # 空白查询没有命中，但不算错误
        self.assertEqual(code, 1)
        self.assertIn("没有命中", out)

    def test_embedder_defaults_to_hashing(self):
        args = build_parser().parse_args(["build", "--export", str(FIXTURE)])
        self.assertEqual(args.embedder, "hashing")

    def test_fastembed_selection_reaches_factory_without_loading_model(self):
        # 用确定性的哈希替身隔离模型下载，只验证 CLI 的选择确实传入工厂。
        with patch("chatscope.cli.create_embedder", return_value=HashingEmbedder()) as factory:
            code, _, _ = self._run(
                [
                    "--data-dir",
                    self.data_dir,
                    "--embedder",
                    "fastembed",
                    "build",
                    "--export",
                    str(FIXTURE),
                ]
            )
        self.assertEqual(code, 0)
        factory.assert_called_once_with("fastembed", dim=384, model=None)


if __name__ == "__main__":
    unittest.main()
