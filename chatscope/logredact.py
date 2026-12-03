"""日志脱敏：语料内容只允许出现在用户自己的终端输出里，不允许进日志。

索引文件可以被反推出语料片段，日志同理。日志里只保留长度和哈希指纹，
足以排查"是不是同一条数据"，又不泄露内容本身。
"""

from __future__ import annotations

import hashlib
import logging


def redact(text: str) -> str:
    """把任意语料文本替换成不可还原的指纹描述。"""
    digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:8]
    return f"<redacted len={len(text)} sha1={digest}>"


class RedactingFormatter(logging.Formatter):
    """把日志参数里的字符串一律脱敏后再格式化。

    用法：logger.info("处理消息 %s", msg.text) —— text 不会落到日志里。
    数字等非字符串参数原样保留，方便记录计数、耗时等指标。
    """

    def format(self, record: logging.LogRecord) -> str:
        original = record.args
        if original:
            if isinstance(original, dict):
                record.args = {
                    k: (redact(v) if isinstance(v, str) else v) for k, v in original.items()
                }
            else:
                record.args = tuple(redact(a) if isinstance(a, str) else a for a in original)
        try:
            return super().format(record)
        finally:
            record.args = original


def get_logger(name: str) -> logging.Logger:
    """拿到一个默认带脱敏 formatter 的 logger。"""
    logger = logging.getLogger(name)
    if not any(isinstance(h, logging.StreamHandler) for h in logger.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(RedactingFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        logger.addHandler(handler)
    return logger
