import _bootstrap  # noqa: F401  测试护栏：隔离数据目录 + 禁网

import unittest
from pathlib import Path

from chatscope.chunking import ChunkConfig, chunk_messages
from chatscope.parser import load_export

FIXTURE = Path(__file__).parent / "fixtures" / "sample_chat.json"


def _msg(mid, ts, conv_id="c1", conv_name="摸鱼群", sender="小明", text="你好"):
    from chatscope.parser import Message

    return Message(
        id=mid, conv_id=conv_id, conv_name=conv_name, sender=sender, timestamp=ts, text=text
    )


class TestChunking(unittest.TestCase):
    def test_fixture_splits_on_time_gap(self):
        # fixture 里 s07(1718000360) 与 s08(1718004200) 之间有一个 >1800s 的间隔
        chunks = chunk_messages(load_export(FIXTURE), ChunkConfig())
        self.assertEqual(len(chunks), 2)
        self.assertEqual(len(chunks[0].messages), 7)
        self.assertEqual(len(chunks[1].messages), 7)

    def test_max_messages_split(self):
        messages = [_msg(f"m{i}", 1718000000 + i * 10) for i in range(45)]
        chunks = chunk_messages(messages, ChunkConfig(time_window_seconds=99999, max_messages=20))
        self.assertEqual([len(c.messages) for c in chunks], [20, 20, 5])

    def test_multiple_conversations_separate(self):
        messages = [
            _msg("a1", 100, conv_id="c1", conv_name="摸鱼群"),
            _msg("b1", 100, conv_id="c2", conv_name="摸鱼二群"),
            _msg("a2", 200, conv_id="c1", conv_name="摸鱼群"),
        ]
        chunks = chunk_messages(messages, ChunkConfig())
        self.assertEqual(len(chunks), 2)
        conv_ids = {c.conv_id for c in chunks}
        self.assertEqual(conv_ids, {"c1", "c2"})

    def test_chunk_id_deterministic(self):
        messages = load_export(FIXTURE)
        ids1 = [c.chunk_id for c in chunk_messages(messages)]
        ids2 = [c.chunk_id for c in chunk_messages(messages)]
        self.assertEqual(ids1, ids2)

    def test_chunk_text_contains_sender(self):
        chunks = chunk_messages(load_export(FIXTURE))
        self.assertIn("小明", chunks[0].text)
        self.assertIn(":", chunks[0].text)

    def test_empty_input(self):
        self.assertEqual(chunk_messages([]), [])


if __name__ == "__main__":
    unittest.main()
