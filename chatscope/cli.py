"""命令行入口：建索引 / 查询。

    python -m chatscope.cli build --export 导出.json [--export 另一个.json]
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


def cmd_build(args) -> int:
    chunk_config = ChunkConfig(
        time_window_seconds=args.time_window,
        max_messages=args.max_messages,
    )
    embedder = create_embedder(args.embedder, dim=args.dim)

    messages = []
    for export_path in args.export:
        loaded = load_export(export_path)
        logger.info("已读取导出文件（内容已脱敏）：%s", redact(str(export_path)))
        messages.extend(loaded)
    if not messages:
        print("没有读到任何消息，请检查导出文件。", file=sys.stderr)
        return 2

    chunks = chunk_messages(messages, chunk_config)
    vectors = embedder.embed([c.text for c in chunks])
    with IndexStore.create(_index_dir(args), embedder, chunk_config, rebuild=args.rebuild) as store:
        store.add_chunks(chunks, vectors)
        print(f"索引构建完成：{len(messages)} 条消息 → {store.count()} 个块")
        print(f"索引位置：{store.index_dir}")
        print(f"索引指纹：{store.meta['index_fingerprint']}")
    return 0


def cmd_query(args) -> int:
    embedder = create_embedder(args.embedder, dim=args.dim)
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
    sub = parser.add_subparsers(dest="command", required=True)

    p_build = sub.add_parser("build", help="从导出 JSON 建索引")
    p_build.add_argument("--export", action="append", required=True, help="导出 JSON，可传多次")
    p_build.add_argument("--time-window", type=int, default=1800, help="时间窗（秒），默认 1800")
    p_build.add_argument("--max-messages", type=int, default=20, help="单块最大消息数，默认 20")
    p_build.add_argument("--rebuild", action="store_true", help="覆盖已有索引")
    p_build.set_defaults(func=cmd_build)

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
