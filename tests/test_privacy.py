"""隐私护栏测试：网络禁用生效、日志脱敏、数据目录隔离。

把修复还原后哪条用例会变红：
- 去掉 _bootstrap 的 socket 补丁 → test_network_blocked 变红；
- 日志直接打印原文 → test_log_redaction 变红；
- 数据目录指回用户目录 → test_data_dir_isolated 变红。
"""

import _bootstrap  # noqa: F401  测试护栏：隔离数据目录 + 禁网

import logging
import os
import socket
import tempfile
import unittest
from pathlib import Path

from chatscope.logredact import RedactingFormatter, redact


@unittest.skipIf(_bootstrap.network_allowed(), "已显式允许联网（CHATSCOPE_TESTS_ALLOW_NETWORK=1）")
class TestNetworkGuard(unittest.TestCase):
    def test_network_blocked_socket(self):
        with self.assertRaises(RuntimeError):
            socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    def test_network_blocked_create_connection(self):
        with self.assertRaises(RuntimeError):
            socket.create_connection(("127.0.0.1", 80), timeout=1)

    def test_loopback_mock_context_still_blocks_remote(self):
        with _bootstrap.loopback_only():
            with self.assertRaises(RuntimeError):
                socket.create_connection(("192.0.2.1", 80), timeout=1)
            with self.assertRaises(RuntimeError):
                socket.getaddrinfo("example.com", 80)

    def test_network_blocked_getaddrinfo(self):
        with self.assertRaises(RuntimeError):
            socket.getaddrinfo("example.com", 80)


class TestLogRedaction(unittest.TestCase):
    SECRET = "今晚八点开黑别告诉老板"  # 编造语料，仅用于验证脱敏

    def test_redact_hides_content(self):
        out = redact(self.SECRET)
        self.assertNotIn(self.SECRET, out)
        self.assertIn("len=", out)
        self.assertIn("sha1=", out)

    def test_log_record_does_not_leak_text(self):
        record = logging.LogRecord(
            name="t",
            level=logging.INFO,
            pathname="",
            lineno=0,
            msg="处理消息 %s",
            args=(self.SECRET,),
            exc_info=None,
        )
        rendered = RedactingFormatter("%(message)s").format(record)
        self.assertNotIn(self.SECRET, rendered)

    def test_numeric_args_kept(self):
        record = logging.LogRecord(
            name="t",
            level=logging.INFO,
            pathname="",
            lineno=0,
            msg="共 %d 条",
            args=(42,),
            exc_info=None,
        )
        rendered = RedactingFormatter("%(message)s").format(record)
        self.assertIn("42", rendered)


class TestDataDirIsolation(unittest.TestCase):
    def test_data_dir_isolated(self):
        data_dir = Path(os.environ["CHATSCOPE_DATA_DIR"])
        # 必须落在系统临时目录的进程独占子目录，绝不允许指向项目目录
        self.assertEqual(data_dir, _bootstrap.TEST_DATA_DIR)
        self.assertIn(str(Path(tempfile.gettempdir())), str(data_dir.resolve()))
        self.assertNotIn(str(_bootstrap.PROJECT_ROOT), str(data_dir.resolve()))


if __name__ == "__main__":
    unittest.main()
