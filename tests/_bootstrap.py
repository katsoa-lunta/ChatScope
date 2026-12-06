"""测试护栏：每个测试模块第一行都必须 import 本模块。

做三件事：
1. 把项目根目录加入 sys.path，保证 `import chatscope` / `import tools` 可用；
2. 数据目录指向进程独占的临时目录，测试永远不碰用户真实数据；
3. 默认无条件禁止一切真实网络调用（即使环境里配了 Key）。
   确实要联网评测时显式设 CHATSCOPE_TESTS_ALLOW_NETWORK=1，并在 PR 里说明。
"""

from __future__ import annotations

import contextlib
import os
import socket
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

TEST_DATA_DIR = Path(tempfile.mkdtemp(prefix="chatscope-tests-"))
os.environ["CHATSCOPE_DATA_DIR"] = str(TEST_DATA_DIR)

_NETWORK_ALLOWED = os.environ.get("CHATSCOPE_TESTS_ALLOW_NETWORK") == "1"

_GUARD_MESSAGE = (
    "ChatScope 测试护栏：默认禁止一切真实网络调用。"
    "如确需联网评测，显式设 CHATSCOPE_TESTS_ALLOW_NETWORK=1 并在 PR 里说明原因。"
)
_LOOPBACK_GUARD_MESSAGE = "ChatScope 回环测试护栏：只允许 127.0.0.1 / localhost"
_REAL_SOCKET = socket.socket
_REAL_CREATE_CONNECTION = socket.create_connection
_REAL_GETADDRINFO = socket.getaddrinfo


def _blocked(*args, **kwargs):
    raise RuntimeError(_GUARD_MESSAGE)


class _BlockedSocket:
    def __init__(self, *args, **kwargs):
        raise RuntimeError(_GUARD_MESSAGE)


def _require_loopback(host) -> None:
    if isinstance(host, bytes):
        host = host.decode("ascii", errors="ignore")
    if host not in {"127.0.0.1", "localhost"}:
        raise RuntimeError(_LOOPBACK_GUARD_MESSAGE)


class _LoopbackSocket(_REAL_SOCKET):  # type: ignore[valid-type,misc]
    """真实 socket 的测试专用子类，bind/connect 均 fail closed。"""

    def bind(self, address, *args, **kwargs):
        _require_loopback(address[0])
        return super().bind(address, *args, **kwargs)

    def connect(self, address, *args, **kwargs):
        _require_loopback(address[0])
        return super().connect(address, *args, **kwargs)

    def connect_ex(self, address, *args, **kwargs):
        _require_loopback(address[0])
        return super().connect_ex(address, *args, **kwargs)


def _loopback_create_connection(address, *args, **kwargs):
    _require_loopback(address[0])
    return _REAL_CREATE_CONNECTION(address, *args, **kwargs)


def _loopback_getaddrinfo(host, port, *args, **kwargs):
    _require_loopback(host)
    return _REAL_GETADDRINFO(host, port, *args, **kwargs)


@contextlib.contextmanager
def loopback_only():
    """为 http.server mock 开启最小回环网络；离开上下文后恢复完全禁网。"""
    if _NETWORK_ALLOWED:
        yield
        return
    socket.socket = _LoopbackSocket  # type: ignore[assignment,misc]
    socket.create_connection = _loopback_create_connection  # type: ignore[assignment]
    socket.getaddrinfo = _loopback_getaddrinfo  # type: ignore[assignment]
    try:
        yield
    finally:
        socket.socket = _BlockedSocket  # type: ignore[assignment,misc]
        socket.create_connection = _blocked  # type: ignore[assignment]
        socket.getaddrinfo = _blocked  # type: ignore[assignment]


if not _NETWORK_ALLOWED:
    socket.socket = _BlockedSocket  # type: ignore[assignment,misc]
    socket.create_connection = _blocked  # type: ignore[assignment]
    socket.getaddrinfo = _blocked  # type: ignore[assignment]


def network_allowed() -> bool:
    return _NETWORK_ALLOWED
