import _bootstrap  # noqa: F401  测试护栏：默认禁网，仅 mock 上下文放行回环

import contextlib
import io
import json
import socketserver
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from chatscope.cli import main
from chatscope.connectors.chatlog import ChatlogConnector
from chatscope.errors import ConnectorError


def _make_corpus(count=5):
    """全部为小​​明/小红/摸鱼群风格的编造消息。"""
    tz = timezone(timedelta(hours=8))
    base = datetime(2024, 6, 10, 10, 0, tzinfo=tz)
    texts = [
        "周末去爬山吗",
        "好啊，我来带水和零食",
        "周六早上八点集合",
        "收到，我定闹钟",
        "下山后一起吃饭",
    ]
    return [
        {
            "seq": 1718000000000 + index,
            "time": (base + timedelta(minutes=index)).isoformat(),
            "talker": "wxid_moyu_group",
            "talkerName": "摸鱼群",
            "isChatRoom": True,
            "sender": "wxid_ming" if index % 2 == 0 else "wxid_hong",
            "senderName": "小明" if index % 2 == 0 else "小红",
            "isSelf": False,
            "type": 1,
            "subType": 0,
            "content": texts[index % len(texts)],
        }
        for index in range(count)
    ]


class _MockChatlogServer(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):
        # 跳过 HTTPServer 的 getfqdn 反向查询，测试只接触数字回环地址。
        socketserver.TCPServer.server_bind(self)
        self.server_name = "127.0.0.1"
        self.server_port = self.server_address[1]


class _MockChatlogHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urlsplit(self.path)
        if parsed.path != "/api/v1/chatlog":
            self._reply(404, b"not found")
            return
        query = parse_qs(parsed.query, keep_blank_values=True)
        self.server.queries.append(query)
        if self.server.mode == "redirect":
            self.send_response(302)
            self.send_header("Location", "http://192.0.2.1/chatlog")
            self.end_headers()
            return
        if self.server.mode == "rate-limit" and not self.server.rate_limited:
            self.server.rate_limited = True
            self._reply(429, b"rate limited", {"Retry-After": "0"})
            return
        if self.server.mode == "invalid-json":
            self._reply(200, b"this is not json")
            return
        offset = int(query.get("offset", ["0"])[0])
        limit = int(query.get("limit", ["100"])[0])
        rows = self.server.corpus[offset : offset + limit]
        self._reply(200, json.dumps(rows, ensure_ascii=False).encode("utf-8"))

    def _reply(self, status, body, headers=None):
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass  # 防止测试终端打印请求参数。


class TestChatlogConnector(unittest.TestCase):
    def setUp(self):
        self.loopback_context = _bootstrap.loopback_only()
        self.loopback_context.__enter__()
        self.server = _MockChatlogServer(("127.0.0.1", 0), _MockChatlogHandler)
        self.server.corpus = _make_corpus()
        self.server.queries = []
        self.server.mode = "normal"
        self.server.rate_limited = False
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        try:
            self.server.shutdown()
            self.server.server_close()
            self.thread.join(timeout=5)
        finally:
            self.loopback_context.__exit__(None, None, None)

    def test_field_mapping_and_filters(self):
        connector = ChatlogConnector(
            base_url=self.base_url,
            time_range="2024-06-01~2024-06-30",
            talker="摸鱼群",
            page_size=10,
            request_interval=0,
        )
        messages = connector.fetch_messages()
        self.assertEqual(len(messages), 5)
        first = messages[0]
        self.assertEqual(first.id, "1718000000000")
        self.assertEqual(first.conv_id, "wxid_moyu_group")
        self.assertEqual(first.conv_name, "摸鱼群")
        self.assertEqual(first.sender, "小明")
        self.assertEqual(first.text, "周末去爬山吗")
        expected_ts = int(datetime.fromisoformat("2024-06-10T10:00:00+08:00").timestamp())
        self.assertEqual(first.timestamp, expected_ts)
        query = self.server.queries[0]
        self.assertEqual(query["time"], ["2024-06-01~2024-06-30"])
        self.assertEqual(query["talker"], ["摸鱼群"])
        self.assertEqual(query["format"], ["json"])

    def test_pagination_and_request_interval(self):
        connector = ChatlogConnector(
            base_url=self.base_url,
            page_size=2,
            request_interval=0.25,
        )
        with patch("chatscope.connectors.chatlog.time.sleep") as sleep:
            messages = connector.fetch_messages()
        self.assertEqual(len(messages), 5)
        self.assertEqual(
            [query["offset"][0] for query in self.server.queries],
            ["0", "2", "4"],
        )
        self.assertEqual(sleep.call_count, 2)
        sleep.assert_called_with(0.25)

    def test_localhost_is_normalized_to_numeric_loopback(self):
        connector = ChatlogConnector(
            base_url=self.base_url.replace("127.0.0.1", "localhost"),
            request_interval=0,
        )
        self.assertNotIn("localhost", connector.base_url)
        self.assertEqual(len(connector.fetch_messages()), 5)

    def test_non_loopback_and_non_http_urls_are_rejected(self):
        invalid_urls = [
            "http://example.com:5030",
            "http://192.168.1.10:5030",
            "http://localhost.example.com:5030",
            "http://127.0.0.1.example.com:5030",
            "http://[::1]:5030",
            "https://127.0.0.1:5030",
        ]
        for url in invalid_urls:
            with self.subTest(url=url), self.assertRaises(ConnectorError):
                ChatlogConnector(base_url=url)
        self.assertEqual(self.server.queries, [])

    def test_invalid_time_and_page_size_are_rejected(self):
        with self.assertRaises(ConnectorError):
            ChatlogConnector(base_url=self.base_url, time_range="2024-06-30~2024-06-01")
        with self.assertRaises(ConnectorError):
            ChatlogConnector(base_url=self.base_url, page_size=0)

    def test_connection_failure_has_startup_hint(self):
        probe = _MockChatlogServer(("127.0.0.1", 0), _MockChatlogHandler)
        unused_url = f"http://127.0.0.1:{probe.server_port}"
        probe.server_close()
        connector = ChatlogConnector(base_url=unused_url, timeout=0.2, max_retries=0)
        with self.assertRaises(ConnectorError) as caught:
            connector.fetch_messages()
        self.assertIn("chatlog server", str(caught.exception))
        self.assertIn("无法连接", str(caught.exception))

    def test_invalid_json_has_actionable_error(self):
        self.server.mode = "invalid-json"
        with self.assertRaises(ConnectorError) as caught:
            ChatlogConnector(base_url=self.base_url, request_interval=0).fetch_messages()
        self.assertIn("format=json", str(caught.exception))

    def test_malformed_message_has_actionable_error(self):
        self.server.corpus = [{"seq": 1, "time": "2024-06-10T10:00:00+08:00"}]
        with self.assertRaises(ConnectorError) as caught:
            ChatlogConnector(base_url=self.base_url, request_interval=0).fetch_messages()
        self.assertIn("talker", str(caught.exception))

    def test_rate_limit_is_retried(self):
        self.server.mode = "rate-limit"
        self.server.corpus = _make_corpus(1)
        connector = ChatlogConnector(
            base_url=self.base_url,
            page_size=2,
            request_interval=0,
            max_retries=1,
        )
        with patch("chatscope.connectors.chatlog.time.sleep") as sleep:
            messages = connector.fetch_messages()
        self.assertEqual(len(messages), 1)
        self.assertEqual(len(self.server.queries), 2)
        sleep.assert_called_once_with(0.0)

    def test_redirect_is_not_followed(self):
        self.server.mode = "redirect"
        with self.assertRaises(ConnectorError) as caught:
            ChatlogConnector(base_url=self.base_url, request_interval=0).fetch_messages()
        self.assertIn("重定向", str(caught.exception))

    def test_cli_ingest_builds_searchable_index(self):
        with tempfile.TemporaryDirectory() as data_dir:
            out, err = io.StringIO(), io.StringIO()
            argv = [
                "--data-dir",
                data_dir,
                "ingest-chatlog",
                "--base-url",
                self.base_url,
                "--page-size",
                "2",
                "--request-interval",
                "0",
            ]
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(argv)
            self.assertEqual(code, 0, err.getvalue())
            self.assertIn("5 条消息", out.getvalue())

            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["--data-dir", data_dir, "query", "爬山", "--top-k", "1"])
            self.assertEqual(code, 0, err.getvalue())
            self.assertIn("周末去爬山吗", out.getvalue())
            self.assertIn("小明", out.getvalue())


if __name__ == "__main__":
    unittest.main()
