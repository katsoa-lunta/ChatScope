"""命令行入口：建索引 / 查询。

    python -m chatscope.cli build --export 导出.json [--export 另一个.json]
    python -m chatscope.cli ingest-chatlog --time 2024-01-01~2024-12-31
    python -m chatscope.cli query "周末爬山" --top-k 5
    python -m chatscope.cli --embedder fastembed build --export 导出.json

数据目录优先级：--data-dir > 环境变量 CHATSCOPE_DATA_DIR > ./data
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

from .chunking import ChunkConfig, chunk_messages
from .connectors.chatlog import DEFAULT_BASE_URL, ChatlogConnector
from .embedding import create_embedder
from .errors import ChatScopeError
from .logredact import get_logger, redact
from .parser import load_export
from .retrieval import search
from .store import IndexStore

logger = get_logger("chatscope.cli")


def _default_data_dir() -> Path:
    env = os.environ.get("CHATSCOPE_DATA_DIR")
    return Path(env) if env else Path("data")


def _index_dir(args) -> Path:
    data_dir = Path(args.data_dir) if args.data_dir else _default_data_dir()
    return data_dir / "index"


def _format_ts(ts: int) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))


def _index_messages(messages, args) -> int:
    """所有数据源共用同一条 chunking → embedding → 索引管线。"""
    chunk_config = ChunkConfig(
        time_window_seconds=args.time_window,
        max_messages=args.max_messages,
    )
    embedder = create_embedder(args.embedder, dim=args.dim, model=args.model)
    chunks = chunk_messages(messages, chunk_config)
    vectors = embedder.embed([c.text for c in chunks])
    with IndexStore.create(_index_dir(args), embedder, chunk_config, rebuild=args.rebuild) as store:
        store.add_chunks(chunks, vectors)
        print(f"索引构建完成：{len(messages)} 条消息 → {store.count()} 个块")
        print(f"索引位置：{store.index_dir}")
        print(f"索引指纹：{store.meta['index_fingerprint']}")
    return 0


def cmd_build(args) -> int:
    messages = []
    for export_path in args.export:
        loaded = load_export(export_path)
        logger.info("已读取导出文件（内容已脱敏）：%s", redact(str(export_path)))
        messages.extend(loaded)
    if not messages:
        print("没有读到任何消息，请检查导出文件。", file=sys.stderr)
        return 2
    return _index_messages(messages, args)


def cmd_ingest_chatlog(args) -> int:
    connector = ChatlogConnector(
        base_url=args.base_url,
        time_range=args.time_range,
        talker=args.talker,
        page_size=args.page_size,
        timeout=args.timeout,
        request_interval=args.request_interval,
        max_retries=args.max_retries,
    )
    # 先确认本地数据可拉取，再初始化 embedder，避免连接失败时白下载模型。
    messages = connector.fetch_messages()
    if not messages:
        print("chatlog 没有返回消息，请检查 --time / --talker 筛选条件。", file=sys.stderr)
        return 2
    print(f"已从本机 chatlog 读取 {len(messages)} 条消息。")
    return _index_messages(messages, args)


def cmd_query(args) -> int:
    embedder = create_embedder(args.embedder, dim=args.dim, model=args.model)
    try:
        with IndexStore.open(_index_dir(args), embedder) as store:
            hits = search(store, embedder, args.query, top_k=args.top_k, rerank=not args.no_rerank)
    except ChatScopeError as exc:
        print(f"无法查询：{exc}", file=sys.stderr)
        return 2
    if not hits:
        print("没有命中。换个说法试试，或先确认索引已构建。")
        return 1
    for rank, hit in enumerate(hits, 1):
        time_range = f"{_format_ts(hit['start_ts'])} ~ {_format_ts(hit['end_ts'])}"
        print(f"\n[{rank}] 得分 {hit['score']:.4f} | {hit['conv_name']} | {time_range}")
        for msg in hit["messages"]:
            print(f"  {msg['sender']}（{_format_ts(msg['timestamp'])}）: {msg['text']}")
    return 0


def _add_index_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--time-window", type=int, default=1800, help="时间窗（秒），默认 1800")
    parser.add_argument("--max-messages", type=int, default=20, help="单块最大消息数，默认 20")
    parser.add_argument("--rebuild", action="store_true", help="覆盖已有索引")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="chatscope",
        description="ChatScope：聊天记录语义搜索（单机自用，语料不出本机）",
    )
    parser.add_argument("--data-dir", help="数据目录（默认读 CHATSCOPE_DATA_DIR，否则 ./data）")
    parser.add_argument(
        "--embedder",
        choices=("hashing", "fastembed"),
        default="hashing",
        help="embedding 实现（默认 hashing，离线零依赖；fastembed 需安装 .[fast]）",
    )
    parser.add_argument("--dim", type=int, default=384, help="哈希 embedding 维度（默认 384）")
    parser.add_argument(
        "--model",
        default=None,
        help="fastembed 模型名（默认 BAAI/bge-small-zh-v1.5；更换后需 --rebuild 重建索引）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_build = sub.add_parser("build", help="从导出 JSON 建索引")
    p_build.add_argument("--export", action="append", required=True, help="导出 JSON，可传多次")
    _add_index_arguments(p_build)
    p_build.set_defaults(func=cmd_build)

    p_ingest = sub.add_parser("ingest-chatlog", help="从本机 chatlog HTTP 服务拉取并建索引")
    p_ingest.add_argument("--base-url", default=DEFAULT_BASE_URL, help="回环服务地址")
    p_ingest.add_argument(
        "--time",
        dest="time_range",
        help="时间筛选：YYYY-MM-DD 或 YYYY-MM-DD~YYYY-MM-DD",
    )
    p_ingest.add_argument("--talker", help="聊天对象 ID、备注名或昵称")
    p_ingest.add_argument("--page-size", type=int, default=100, help="每页消息数，默认 100")
    p_ingest.add_argument("--timeout", type=float, default=10.0, help="单次请求超时秒数")
    p_ingest.add_argument(
        "--request-interval", type=float, default=0.1, help="分页请求间隔秒数，默认 0.1"
    )
    p_ingest.add_argument("--max-retries", type=int, default=2, help="限流/临时错误重试次数")
    _add_index_arguments(p_ingest)
    p_ingest.set_defaults(func=cmd_ingest_chatlog)

    p_query = sub.add_parser("query", help="语义搜索")
    p_query.add_argument("query", help="自然语言查询")
    p_query.add_argument("--top-k", type=int, default=10)
    p_query.add_argument("--no-rerank", action="store_true", help="关闭关键词重排")
    p_query.set_defaults(func=cmd_query)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except ChatScopeError as exc:
        print(f"出错：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
