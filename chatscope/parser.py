"""聊天导出 JSON 的解析与消息建模。

导出格式（编造格式，README 有完整说明）::

    {
      "conversation": {"id": "g1", "name": "摸鱼群"},
      "messages": [
        {"id": "m1", "sender": "小明", "timestamp": 1718000000, "text": "……"}
      ]
    }

一个文件对应一个会话；多会话导出用多个文件，CLI 支持一次传多个文件。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .errors import ParserError


@dataclass(frozen=True)
class Message:
    """一条聊天消息。timestamp 为 Unix 秒级时间戳。"""

    id: str
    conv_id: str
    conv_name: str
    sender: str
    timestamp: int
    text: str


def _require_str(obj: dict, key: str, where: str) -> str:
    value = obj.get(key)
    if not isinstance(value, str) or not value:
        raise ParserError(
            f"{where} 缺少字符串字段 {key!r}（文件可能被截断或不是 ChatScope 导出格式）"
        )
    return value


def _require_int(obj: dict, key: str, where: str) -> int:
    value = obj.get(key)
    # 布尔是 int 的子类，必须显式排除，否则 "true" 会被当成 1
    if isinstance(value, bool) or not isinstance(value, int):
        raise ParserError(f"{where} 缺少整数字段 {key!r}（时间戳应为 Unix 秒）")
    return value


def parse_export(data: dict, *, source: str = "<内存数据>") -> list[Message]:
    """把已解析的 JSON dict 转成消息列表，按 (timestamp, id) 排序。"""
    if not isinstance(data, dict):
        raise ParserError(f"{source}：顶层必须是 JSON 对象")
    conv = data.get("conversation")
    if not isinstance(conv, dict):
        raise ParserError(f"{source}：缺少 conversation 对象")
    conv_id = _require_str(conv, "id", f"{source} conversation")
    conv_name = _require_str(conv, "name", f"{source} conversation")
    raw_messages = data.get("messages")
    if not isinstance(raw_messages, list):
        raise ParserError(f"{source}：messages 必须是数组")

    messages: list[Message] = []
    for i, raw in enumerate(raw_messages):
        where = f"{source} messages[{i}]"
        if not isinstance(raw, dict):
            raise ParserError(f"{where}：每条消息必须是 JSON 对象")
        messages.append(
            Message(
                id=_require_str(raw, "id", where),
                conv_id=conv_id,
                conv_name=conv_name,
                sender=_require_str(raw, "sender", where),
                timestamp=_require_int(raw, "timestamp", where),
                # 空文本消息（如纯图片占位）允许存在，但必须是字符串类型
                text=(
                    raw["text"]
                    if isinstance(raw.get("text"), str)
                    else _require_str(raw, "text", where)
                ),
            )
        )
    # 导出文件不保证有序；索引与 chunk 划分都依赖时间序
    messages.sort(key=lambda m: (m.timestamp, m.id))
    return messages


def load_export(path: str | Path) -> list[Message]:
    """从磁盘读取一个导出 JSON 文件。"""
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ParserError(f"导出文件不存在：{path}") from exc
    except json.JSONDecodeError as exc:
        raise ParserError(f"{path} 不是合法 JSON：{exc}") from exc
    return parse_export(data, source=str(path))
