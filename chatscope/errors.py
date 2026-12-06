"""ChatScope 统一异常类型。"""

from __future__ import annotations


class ChatScopeError(Exception):
    """所有 ChatScope 业务异常的基类。"""


class ParserError(ChatScopeError):
    """聊天导出文件解析失败（格式不对、缺字段等）。"""


class ConnectorError(ChatScopeError):
    """外部本地数据源连接、响应解析或隐私校验失败。"""


class IndexFormatError(ChatScopeError):
    """索引格式版本不兼容：旧索引必须重建，不允许静默兼容。"""


class IndexFingerprintMismatch(ChatScopeError):
    """索引指纹不匹配：模型名 / 维度 / chunking 参数变了，旧索引不可信。"""
