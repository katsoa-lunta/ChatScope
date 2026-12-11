import _bootstrap  # noqa: F401  测试护栏：隔离数据目录 + 禁网

import contextlib
import io
import unittest
from unittest.mock import patch

from chatscope.embedding import HashingEmbedder
from chatscope.web import build_parser, main


class TestWebEmbedderSelection(unittest.TestCase):
    def test_default_is_hashing(self):
        args = build_parser().parse_args([])
        self.assertEqual(args.embedder, "hashing")

    def test_fastembed_selection_reaches_factory_without_binding_socket(self):
        with (
            patch("chatscope.web.create_embedder", return_value=HashingEmbedder()) as factory,
            patch("chatscope.web.HTTPServer") as server_type,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            code = main(["--embedder", "fastembed", "--port", "8765"])

        self.assertEqual(code, 0)
        factory.assert_called_once_with("fastembed", dim=384, model=None)
        server_type.return_value.serve_forever.assert_called_once_with()
        server_type.return_value.server_close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
