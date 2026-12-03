"""基准脚本：编造数据冷启动建索引 + 检索耗时。

    python -m tools.benchmark --messages 100000 --queries 20

注意：本脚本只用编造数据，打印的数字也只对应编造数据。
性能底线（CI 基准机，4 核 CPU）：10 万条消息冷启动建索引 < 10 分钟，
单次检索 P95 < 300ms（指 fastembed + sqlite-vec 增强路径；
纯标准库参考路径会慢一些，测试里用小规模语料验证趋势）。
"""

from __future__ import annotations

import argparse
import statistics
import tempfile
import time
from pathlib import Path

from chatscope.chunking import ChunkConfig, chunk_messages
from chatscope.embedding import HashingEmbedder
from chatscope.retrieval import search
from chatscope.store import IndexStore
from tools.make_fixture_data import generate_messages

QUERY_POOL = [
    "哪家奶茶好喝",
    "周末一起去爬山",
    "晚上开黑打游戏",
    "加班太累想辞职",
    "猫咪拆家怎么办",
    "中午外卖吃什么",
    "健身卡要不要办",
    "最近上映的电影",
    "火锅局约起来",
    "国庆旅行攻略",
]


def run_benchmark(message_count: int, query_count: int, data_dir: str | Path) -> dict:
    """在 data_dir 里跑一轮基准，返回耗时指标字典（秒）。"""
    data_dir = Path(data_dir)
    exports = generate_messages(message_count)
    messages = [m for export in exports for m in _flatten(export)]

    embedder = HashingEmbedder()
    config = ChunkConfig()

    t0 = time.perf_counter()
    chunks = chunk_messages(messages, config)
    vectors = embedder.embed([c.text for c in chunks])
    with IndexStore.create(data_dir / "index", embedder, config, rebuild=True) as store:
        store.add_chunks(chunks, vectors)
        build_seconds = time.perf_counter() - t0

        latencies = []
        hits_total = 0
        for i in range(query_count):
            query = QUERY_POOL[i % len(QUERY_POOL)]
            t1 = time.perf_counter()
            hits = search(store, embedder, query, top_k=10)
            latencies.append(time.perf_counter() - t1)
            hits_total += len(hits)

    latencies.sort()
    p95 = latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))]
    return {
        "message_count": len(messages),
        "chunk_count": len(chunks),
        "build_seconds": build_seconds,
        "query_count": query_count,
        "avg_query_seconds": statistics.fmean(latencies),
        "p95_query_seconds": p95,
        "hits_total": hits_total,
    }


def _flatten(export: dict):
    from chatscope.parser import parse_export

    return parse_export(export)


def main() -> None:
    parser = argparse.ArgumentParser(description="ChatScope 基准（编造数据）")
    parser.add_argument("--messages", type=int, default=100000)
    parser.add_argument("--queries", type=int, default=20)
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="chatscope-bench-") as tmp:
        result = run_benchmark(args.messages, args.queries, tmp)
    print("== ChatScope 基准结果（编造语料）==")
    print(f"消息数：{result['message_count']}，块数：{result['chunk_count']}")
    print(f"冷启动建索引耗时：{result['build_seconds']:.2f} 秒")
    print(
        f"检索 {result['query_count']} 次：平均 {result['avg_query_seconds'] * 1000:.1f} ms，"
        f"P95 {result['p95_query_seconds'] * 1000:.1f} ms"
    )
    print(f"命中总数：{result['hits_total']}")


if __name__ == "__main__":
    main()
