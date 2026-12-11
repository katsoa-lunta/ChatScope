"""极简本地 Web 界面：http.server 实现，只绑定 127.0.0.1，不对外暴露。

    python -m chatscope.web --port 8765

单机自用工具，没有鉴权；绑定回环地址是底线，切勿改成 0.0.0.0。
"""

from __future__ import annotations

import argparse
import html
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .embedding import HashingEmbedder, create_embedder
from .errors import ChatScopeError
from .retrieval import search
from .store import IndexStore

_PAGE = """<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>ChatScope 本地搜索</title>
<style>
body {{ font-family: system-ui, sans-serif; max-width: 760px; margin: 2em auto; padding: 0 1em; }}
input[type=text] {{ width: 70%; padding: .5em; }}
button {{ padding: .5em 1em; }}
.hit {{ border: 1px solid #ddd; border-radius: 8px; padding: .8em; margin: .8em 0; }}
.meta {{ color: #888; font-size: .85em; }}
.msg {{ margin: .2em 0; }}
.sender {{ color: #376; font-weight: 600; }}
</style></head>
<body>
<h1>ChatScope 本地搜索</h1>
<p class="meta">只在本地处理，索引与语料都不出本机。</p>
<form method="get" action="/search">
  <input type="text" name="q" value="{q}" placeholder="用自然语言描述你想找的聊天内容">
  <button type="submit">搜索</button>
</form>
{results}
</body></html>"""


def _format_ts(ts: int) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))


def _render_results(hits: list[dict]) -> str:
    if not hits:
        return "<p>没有命中。</p>"
    blocks = []
    for hit in hits:
        meta = (
            f"得分 {hit['score']:.4f} | {html.escape(hit['conv_name'])} | "
            f"{_format_ts(hit['start_ts'])} ~ {_format_ts(hit['end_ts'])}"
        )
        msgs = "".join(
            f"<p class='msg'><span class='sender'>{html.escape(m['sender'])}</span>"
            f"（{_format_ts(m['timestamp'])}）：{html.escape(m['text'])}</p>"
            for m in hit["messages"]
        )
        blocks.append(f"<div class='hit'><p class='meta'>{meta}</p>{msgs}</div>")
    return "".join(blocks)


def make_handler(index_dir, embedder=None):
    # 复用同一个实例，fastembed 的 ONNX 会话只需在首次查询时加载一次。
    if embedder is None:
        embedder = HashingEmbedder()

    class Handler(BaseHTTPRequestHandler):
        def _send(self, body: str, status: int = 200) -> None:
            payload = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self) -> None:  # noqa: N802 - http.server 约定的方法名
            parsed = urlparse(self.path)
            if parsed.path == "/":
                self._send(_PAGE.format(q="", results=""))
                return
            if parsed.path == "/search":
                query = parse_qs(parsed.query).get("q", [""])[0].strip()
                if not query:
                    self._send(_PAGE.format(q="", results="<p>请输入查询。</p>"))
                    return
                try:
                    with IndexStore.open(index_dir, embedder) as store:
                        hits = search(store, embedder, query, top_k=10)
                    results = _render_results(hits)
                except ChatScopeError as exc:
                    results = f"<p>无法查询：{html.escape(str(exc))}</p>"
                self._send(_PAGE.format(q=html.escape(query), results=results))
                return
            self._send("<p>404</p>", status=404)

        def log_message(self, fmt, *args):  # 访问日志不落语料，只保留状态行
            return

    return Handler


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="ChatScope 本地 Web 界面（仅 127.0.0.1）")
    parser.add_argument("--data-dir", default=None, help="数据目录，默认 ./data")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--embedder",
        choices=("hashing", "fastembed"),
        default="hashing",
        help="查询所用 embedding，必须与建索引时一致（默认 hashing）",
    )
    parser.add_argument("--dim", type=int, default=384, help="哈希 embedding 维度（默认 384）")
    parser.add_argument(
        "--model",
        default=None,
        help="fastembed 模型名（默认 BAAI/bge-small-zh-v1.5；必须与建索引时一致）",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        embedder = create_embedder(args.embedder, dim=args.dim, model=args.model)
    except ChatScopeError as exc:
        print(f"出错：{exc}", file=sys.stderr)
        return 2

    index_dir = Path(args.data_dir or "data") / "index"
    server = HTTPServer(("127.0.0.1", args.port), make_handler(index_dir, embedder))
    print(f"已启动：http://127.0.0.1:{args.port} （仅本机访问，Ctrl+C 停止）")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
