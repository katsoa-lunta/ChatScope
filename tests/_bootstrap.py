"""测试护栏：每个测试模块第一行都必须 import 本模块。

做三件事：
1. 把项目根目录加入 sys.path，保证 `import chatscope` / `import tools` 可用；
2. 数据目录指向进程独占的临时目录，测试永远不碰用户真实数据；
3. 默认无条件禁止一切真实网络调用（即使环境里配了 Key）。
   确实要联网评测时显式设 CHATSCOPE_TESTS_ALLOW_NETWORK=1，并在 PR 里说明。
"""

from __future__ import annotations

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


def _blocked(*args, **kwargs):
    raise RuntimeError(_GUARD_MESSAGE)


class _BlockedSocket:
    def __init__(self, *args, **kwargs):
        raise RuntimeError(_GUARD_MESSAGE)


if not _NETWORK_ALLOWED:
    socket.socket = _BlockedSocket  # type: ignore[assignment,misc]
    socket.create_connection = _blocked  # type: ignore[assignment]
    socket.getaddrinfo = _blocked  # type: ignore[assignment]


def network_allowed() -> bool:
    return _NETWORK_ALLOWED
