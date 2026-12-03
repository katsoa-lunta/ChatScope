import _bootstrap  # noqa: F401  测试护栏：隔离数据目录 + 禁网

import json
import tempfile
import unittest
from pathlib import Path

from chatscope.errors import ParserError
from chatscope.parser import load_export, parse_export

FIXTURE = Path(__file__).parent / "fixtures" / "sample_chat.json"


class TestParser(unittest.TestCase):
    def test_load_fixture(self):
        messages = load_export(FIXTURE)
        self.assertEqual(len(messages), 14)
        self.assertEqual(messages[0].conv_name, "摸鱼群")
        self.assertEqual(messages[0].conv_id, "g-sample")
        self.assertTrue(all(m.conv_id == "g-sample" for m in messages))

    def test_sorted_by_timestamp(self):
        data = json.loads(FIXTURE.read_text(encoding="utf-8"))
        data["messages"].reverse()  # 打乱顺序，解析后必须恢复时间序
        messages = parse_export(data)
        ts = [m.timestamp for m in messages]
        self.assertEqual(ts, sorted(ts))

    def test_missing_conversation(self):
        with self.assertRaises(ParserError):
            parse_export({"messages": []})

    def test_missing_message_field(self):
        bad = {
            "conversation": {"id": "g1", "name": "摸鱼群"},
            "messages": [{"id": "m1", "sender": "小明"}],  # 缺 timestamp / text
        }
        with self.assertRaises(ParserError):
            parse_export(bad)

    def test_bool_timestamp_rejected(self):
        bad = {
            "conversation": {"id": "g1", "name": "摸鱼群"},
            "messages": [{"id": "m1", "sender": "小明", "timestamp": True, "text": "hi"}],
        }
        with self.assertRaises(ParserError):
            parse_export(bad)

    def test_file_not_found(self):
        with self.assertRaises(ParserError):
            load_export("不存在的文件.json")

    def test_invalid_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text("{不是json", encoding="utf-8")
            with self.assertRaises(ParserError):
                load_export(path)


if __name__ == "__main__":
    unittest.main()
