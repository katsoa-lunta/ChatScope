"""chunking：按会话 + 时间窗把消息切成可检索的块。

切分规则（两个条件先到先切）：
1. 相邻消息时间差超过 time_window_seconds —— 话题大概率已经切换；
2. 单块消息数达到 max_messages —— 避免超长块稀释 embedding 信号。

chunking 参数会进入索引指纹：改动参数必须重建索引，见 store.py。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from .parser import Message

DEFAULT_TIME_WINDOW_SECONDS = 1800
DEFAULT_MAX_MESSAGES = 20


@dataclass(frozen=True)
class ChunkConfig:
    time_window_seconds: int = DEFAULT_TIME_WINDOW_SECONDS
    max_messages: int = DEFAULT_MAX_MESSAGES

    def to_dict(self) -> dict:
        return {
            "time_window_seconds": self.time_window_seconds,
            "max_messages": self.max_messages,
        }

    @classmethod
    def from_dict(cls, data: dict) -> ChunkConfig:
        return cls(
            time_window_seconds=int(data["time_window_seconds"]),
            max_messages=int(data["max_messages"]),
        )


@dataclass
class Chunk:
    chunk_id: str
    conv_id: str
    conv_name: str
    start_ts: int
    end_ts: int
    messages: list[Message]
    text: str  # 拼接了发送者的纯文本，embedding 与关键词重叠都基于它


def _chunk_id(conv_id: str, messages: list[Message]) -> str:
    # 确定性 ID：同一份导出重跑得到同一个 chunk_id，便于增量与排错
    raw = f"{conv_id}|{messages[0].id}|{messages[-1].id}|{len(messages)}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _make_chunk(conv_id: str, conv_name: str, messages: list[Message]) -> Chunk:
    return Chunk(
        chunk_id=_chunk_id(conv_id, messages),
        conv_id=conv_id,
        conv_name=conv_name,
        start_ts=messages[0].timestamp,
        end_ts=messages[-1].timestamp,
        messages=list(messages),
        text="\n".join(f"{m.sender}: {m.text}" for m in messages),
    )


def chunk_messages(messages: list[Message], config: ChunkConfig | None = None) -> list[Chunk]:
    """把消息列表切成块。输入允许混合多个会话，内部按会话分组处理。"""
    config = config or ChunkConfig()
    by_conv: dict[tuple[str, str], list[Message]] = {}
    for msg in messages:
        by_conv.setdefault((msg.conv_id, msg.conv_name), []).append(msg)

    chunks: list[Chunk] = []
    for (conv_id, conv_name), conv_msgs in by_conv.items():
        conv_msgs.sort(key=lambda m: (m.timestamp, m.id))
        current: list[Message] = []
        for msg in conv_msgs:
            gap = msg.timestamp - current[-1].timestamp if current else 0
            over_window = gap > config.time_window_seconds
            if current and (over_window or len(current) >= config.max_messages):
                chunks.append(_make_chunk(conv_id, conv_name, current))
                current = []
            current.append(msg)
        if current:
            chunks.append(_make_chunk(conv_id, conv_name, current))

    chunks.sort(key=lambda c: (c.start_ts, c.chunk_id))
    return chunks
