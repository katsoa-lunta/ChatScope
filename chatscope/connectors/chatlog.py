"""chatlog 本地 HTTP API 数据源。

适配 chatlog v0.0.30 文档中的 ``GET /api/v1/chatlog``。上游当前已移除代码，
这里只依赖其历史公开 API 与消息 JSON 字段，不下载或执行 chatlog 本身。
"""

from __future__ import annotations

import hashlib
import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime
from urllib.parse import urlencode, urlsplit

from ..errors import ConnectorError
from ..parser import Message

DEFAULT_BASE_URL = "http://127.0.0.1:5030"
CHATLOG_PATH = "/api/v1/chatlog"
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost"}
_RETRYABLE_STATUS = {429, 500, 502, 503, 504}


def _normalize_base_url(base_url: str) -> str:
    """只保留经过校验的 IPv4 回环 endpoint，避免代理解析与 DNS rebinding。"""
    if not isinstance(base_url, str) or not base_url:
        raise ConnectorError("chatlog base_url 不能为空")
    try:
        parsed = urlsplit(base_url)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise ConnectorError(f"chatlog base_url 无效：{exc}") from exc
    if parsed.scheme.lower() != "http" or hostname not in _LOOPBACK_HOSTS:
        raise ConnectorError(
            "chatlog 仅允许 http://127.0.0.1 或 http://localhost 回环地址；"
            "为保护聊天语料，已拒绝远程地址"
        )
    if parsed.username is not None or parsed.password is not None:
        raise ConnectorError("chatlog base_url 不允许包含用户名或密码")
    if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise ConnectorError("chatlog base_url 只能包含协议、回环主机和端口")
    # localhost 也固定转成 127.0.0.1，连接阶段不再做主机名解析。
    netloc = "127.0.0.1" if port in (None, 80) else f"127.0.0.1:{port}"
    return f"http://{netloc}"


def _validate_time_range(value: str | None) -> str | None:
    if value is None:
        return None
    parts = value.split("~")
    if len(parts) not in (1, 2) or not all(parts):
        raise ConnectorError("chatlog 时间格式应为 YYYY-MM-DD 或 YYYY-MM-DD~YYYY-MM-DD")
    try:
        dates = [date.fromisoformat(part) for part in parts]
    except ValueError as exc:
        raise ConnectorError("chatlog 时间格式应为 YYYY-MM-DD 或 YYYY-MM-DD~YYYY-MM-DD") from exc
    if any(part != parsed.isoformat() for part, parsed in zip(parts, dates, strict=True)):
        raise ConnectorError("chatlog 时间必须使用带连字符的 YYYY-MM-DD 格式")
    if len(dates) == 2 and dates[0] > dates[1]:
        raise ConnectorError("chatlog 时间范围的开始日期不能晚于结束日期")
    return value


def _optional_string(raw: dict, key: str, where: str) -> str:
    value = raw.get(key)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ConnectorError(f"{where} 的 {key!r} 字段必须是字符串")
    return value


def _parse_timestamp(value: object, where: str) -> int:
    # chatlog 的 time.Time JSON 是 ISO 8601；数字形式仅用于兼容旧导出和简单 mock。
    if isinstance(value, bool):
        raise ConnectorError(f"{where} 缺少有效的 time 字段")
    if isinstance(value, (int, float)):
        seconds = float(value)
        if abs(seconds) >= 100_000_000_000:  # 毫秒时间戳
            seconds /= 1000
        return int(seconds)
    if not isinstance(value, str) or not value.strip():
        raise ConnectorError(f"{where} 缺少有效的 time 字段（应为 ISO 8601）")
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = f"{text[:-1]}+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ConnectorError(f"{where} 的 time 不是有效 ISO 8601 时间") from exc
    # 没有时区的旧数据按本机时间解释，与 chatlog 的本地服务语义一致。
    return int(parsed.timestamp())


def _message_id(raw: dict, position: int) -> str:
    seq = raw.get("seq", raw.get("id"))
    if isinstance(seq, (str, int)) and not isinstance(seq, bool) and str(seq):
        return str(seq)
    # 非标准响应没有 seq 时仍生成可复现 ID；位置用于区分完全相同的重复消息。
    canonical = json.dumps(raw, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:20]
    return f"chatlog-{digest}-{position}"


def _to_message(raw: dict, position: int) -> Message:
    where = f"chatlog 第 {position + 1} 条消息"
    talker = raw.get("talker")
    if not isinstance(talker, str) or not talker:
        raise ConnectorError(f"{where} 缺少字符串字段 'talker'")
    content = raw.get("content")
    if not isinstance(content, str):
        raise ConnectorError(f"{where} 缺少字符串字段 'content'")
    sender_name = _optional_string(raw, "senderName", where)
    sender_id = _optional_string(raw, "sender", where)
    talker_name = _optional_string(raw, "talkerName", where)
    sender = sender_name or sender_id
    if not sender:
        sender = "我" if raw.get("isSelf") is True else "未知发送者"
    return Message(
        id=_message_id(raw, position),
        conv_id=talker,
        conv_name=talker_name or talker,
        sender=sender,
        timestamp=_parse_timestamp(raw.get("time"), where),
        text=content,
    )


def _extract_rows(data: object) -> list[dict]:
    # v0.0.30 实际示例是顶层数组；messages 包装用于兼容常见代理/旧版本响应。
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict) and isinstance(data.get("messages"), list):
        rows = data["messages"]
    else:
        raise ConnectorError(
            "chatlog 响应格式不兼容：预期 JSON 数组或包含 messages 数组的对象；"
            "请确认使用 chatlog v0.0.30 兼容接口及 format=json"
        )
    if not all(isinstance(row, dict) for row in rows):
        raise ConnectorError("chatlog 响应中的每条消息都必须是 JSON 对象")
    return rows


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # 即使目标是远程地址也绝不跟随，避免回环服务把语料转发出去。
        return None


def _retry_delay(error: urllib.error.HTTPError, attempt: int) -> float:
    retry_after = error.headers.get("Retry-After") if error.headers else None
    if retry_after is not None:
        try:
            return min(30.0, max(0.0, float(retry_after)))
        except ValueError:
            pass  # HTTP 日期格式不必要地为本地工具引入完整解析，退回指数退避。
    return min(30.0, float(2**attempt))


@dataclass(frozen=True)
class ChatlogConnector:
    """从本机 chatlog 服务分页拉取消息并转换为 ChatScope Message。"""

    base_url: str = DEFAULT_BASE_URL
    time_range: str | None = None
    talker: str | None = None
    page_size: int = 100
    timeout: float = 10.0
    request_interval: float = 0.1
    max_retries: int = 2

    def __post_init__(self) -> None:
        object.__setattr__(self, "base_url", _normalize_base_url(self.base_url))
        object.__setattr__(self, "time_range", _validate_time_range(self.time_range))
        if isinstance(self.page_size, bool) or not isinstance(self.page_size, int):
            raise ConnectorError("chatlog page_size 必须是正整数")
        if self.page_size <= 0:
            raise ConnectorError("chatlog page_size 必须大于 0")
        if self.timeout <= 0:
            raise ConnectorError("chatlog timeout 必须大于 0 秒")
        if self.request_interval < 0:
            raise ConnectorError("chatlog request_interval 不能小于 0 秒")
        if self.max_retries < 0:
            raise ConnectorError("chatlog max_retries 不能小于 0")
        if self.talker is not None and not self.talker:
            raise ConnectorError("chatlog talker 过滤条件不能为空字符串")

    def _request_page(self, opener, offset: int) -> list[dict]:
        query = {
            "format": "json",
            "limit": str(self.page_size),
            "offset": str(offset),
        }
        if self.time_range:
            query["time"] = self.time_range
        if self.talker:
            query["talker"] = self.talker
        url = f"{self.base_url}{CHATLOG_PATH}?{urlencode(query)}"
        request = urllib.request.Request(
            url,
            headers={
                "Accept": "application/json",
                "User-Agent": "ChatScope-Chatlog-Connector",
            },
        )
        for attempt in range(self.max_retries + 1):
            try:
                with opener.open(request, timeout=self.timeout) as response:
                    body = response.read()
                break
            except urllib.error.HTTPError as exc:
                retry = exc.code in _RETRYABLE_STATUS and attempt < self.max_retries
                delay = _retry_delay(exc, attempt)
                code = exc.code
                exc.close()
                if retry:
                    time.sleep(delay)
                    continue
                if 300 <= code < 400:
                    raise ConnectorError("chatlog 返回重定向；为保护语料，连接器不会跟随") from exc
                raise ConnectorError(
                    f"chatlog 返回 HTTP {code}；请检查服务状态以及是否兼容 "
                    "GET /api/v1/chatlog（适配 v0.0.30）"
                ) from exc
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                raise ConnectorError(
                    "无法连接本机 chatlog 服务。请先运行 `chatlog server` "
                    "或在界面中开启 HTTP 服务，并确认地址为 "
                    f"{self.base_url}（{exc}）"
                ) from exc
        try:
            data = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ConnectorError(
                "chatlog 返回的不是合法 UTF-8 JSON；请确认接口支持 format=json （适配 v0.0.30）"
            ) from exc
        return _extract_rows(data)

    def fetch_messages(self) -> list[Message]:
        """拉取全部筛选结果；空页或短页表示结束，重复页会触发防死循环报错。"""
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),  # 环境代理会把本机语料交给第三方，必须禁用。
            _NoRedirect(),
        )
        messages: list[Message] = []
        seen_pages: set[str] = set()
        offset = 0
        while True:
            if offset and self.request_interval:
                time.sleep(self.request_interval)
            rows = self._request_page(opener, offset)
            if not rows:
                break
            canonical = json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            fingerprint = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
            if fingerprint in seen_pages:
                raise ConnectorError("chatlog 分页返回了重复页面；服务端可能未正确处理 offset")
            seen_pages.add(fingerprint)
            messages.extend(_to_message(row, offset + index) for index, row in enumerate(rows))
            if len(rows) < self.page_size:
                break
            offset += len(rows)
        messages.sort(key=lambda message: (message.timestamp, message.id))
        return messages


def fetch_chatlog_messages(**kwargs) -> list[Message]:
    """函数式入口，便于其他本地管线复用。"""
    return ChatlogConnector(**kwargs).fetch_messages()
