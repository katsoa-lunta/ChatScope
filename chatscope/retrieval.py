"""检索管线：向量召回 top-k + 关键词重叠 rerank。

rerank 的理由：哈希 embedding 本质是词面相似度，长 chunk 容易因为
词多而"稀释"掉关键 token 的权重。关键词重叠给精确命中的 chunk
一个稳定的加分项，两个信号互补。重叠权重 0.15 是调参踩坑后的值：
再大就会压过向量信号，导致只命中一个常见词的 chunk 排名虚高。
"""

from __future__ import annotations

from .embedding import tokenize

RERANK_OVERLAP_WEIGHT = 0.15
CANDIDATE_FACTOR = 4  # rerank 前先放大召回，避免向量阶段就把好结果截断


def search(
    store,
    embedder,
    query: str,
    top_k: int = 10,
    *,
    rerank: bool = True,
) -> list[dict]:
    """返回命中 chunk 列表，按最终得分降序。每个命中包含完整消息列表。"""
    if not query.strip() or top_k <= 0:
        return []
    query_vec = embedder.embed([query])[0]
    recall_n = top_k * CANDIDATE_FACTOR if rerank else top_k
    candidates = store.search(query_vec, top_k=recall_n)
    if not candidates:
        return []

    chunk_ids = [cid for cid, _ in candidates]
    rows = store.get_chunks(chunk_ids)

    if rerank:
        query_tokens = set(tokenize(query))
        rescored = []
        for cid, base_score in candidates:
            row = rows.get(cid)
            if row is None:
                continue
            chunk_tokens = set(tokenize(row["text"]))
            overlap = len(query_tokens & chunk_tokens) / max(1, len(query_tokens))
            rescored.append((cid, base_score + RERANK_OVERLAP_WEIGHT * overlap))
        rescored.sort(key=lambda item: (-item[1], item[0]))
        candidates = rescored[:top_k]

    hits = []
    for cid, score in candidates:
        row = rows.get(cid)
        if row is None:
            continue
        hits.append({**row, "score": round(score, 6)})
    return hits
