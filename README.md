**English** | [简体中文](README.zh-CN.md)

# ChatScope

> **Local-first semantic search for your chat exports — your data never leaves your machine.**

[![Python >=3.10](https://img.shields.io/badge/python-%3E%3D3.10-3776AB)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
![Local-first](https://img.shields.io/badge/local--first-privacy-0a7d64)

ChatScope turns exported chat history into a private, searchable local index. Ask natural-language
questions, retrieve the original messages, and inspect everything on your own machine. The default
path uses only the Python standard library; optional FastEmbed support adds real semantic vectors
with local ONNX CPU inference.

## Part of the Local Privacy Toolbox

| Project | What it does |
| --- | --- |
| [ChatScope](https://github.com/katsoa-lunta/ChatScope) | Semantic search for chat exports |
| [VoiceTrail](https://github.com/katsoa-lunta/VoiceTrail) | Local voice-message transcription & analysis |
| [MineDB](https://github.com/katsoa-lunta/MineDB) | Personal data warehouse with Text2SQL |
| [GroupGraph](https://github.com/katsoa-lunta/GroupGraph) | Group-chat social graph analysis |
| [PhotoNest](https://github.com/katsoa-lunta/PhotoNest) | Local smart photo album |
| [MiniMe](https://github.com/katsoa-lunta/MiniMe) | Fine-tune a digital twin of your texting style |

![Real ChatScope FastEmbed queries against synthetic Chinese chat messages](docs/demo.png)

*Real FastEmbed CLI results on the bundled synthetic fixture: English queries find semantically
related Chinese messages, even without literal keyword overlap. Reproduce the image with
`python -m tools.make_demo_image` (requires the optional FastEmbed dependencies and Pillow).*

## Features

- **Local-first and private:** embeddings, indexes, queries, and results stay on your machine.
- **Two embedding paths:** a deterministic, zero-dependency hashing baseline for lexical retrieval,
  or real semantic embeddings through [FastEmbed](https://github.com/qdrant/fastembed).
- **Real semantic search:** the default `BAAI/bge-small-zh-v1.5` model produces 512-dimensional
  vectors and runs locally on CPU through ONNX Runtime.
- **Simple local storage:** chat chunks and vectors live in SQLite; no server, Docker, or cloud account.
- **Context-aware chunking:** split conversations by time window and maximum message count, then
  return complete source messages with every hit.
- **Hybrid ranking:** cosine-similarity recall followed by a keyword-overlap reranker.
- **A minimal local Web UI:** binds only to `127.0.0.1`.
- **Fail-closed index compatibility:** model, dimension, and chunking fingerprints prevent silently
  querying an index with the wrong embedder.
- **Privacy guardrails in tests:** real network calls are blocked by default, and logs redact message
  content.

## Quick start

ChatScope requires **Python 3.10+**. Clone the repository and install it in a virtual environment:

```bash
git clone https://github.com/katsoa-lunta/ChatScope.git
cd ChatScope
python -m venv .venv
source .venv/bin/activate             # Windows: .venv\Scripts\activate
pip install -e .
```

Build an index from one or more JSON exports, then query it:

```bash
chatscope build --export export-a.json --export export-b.json
chatscope query "that weekend hiking trip" --top-k 5
```

The equivalent module invocation is `python -m chatscope.cli ...`. By default, ChatScope stores its
index under `./data`. Override that with `--data-dir /path/to/data` or the `CHATSCOPE_DATA_DIR`
environment variable.

To use the local Web UI:

```bash
python -m chatscope.web --port 8765
# Open http://127.0.0.1:8765
```

## Real semantic vectors with FastEmbed

The default `hashing` embedder is an offline, standard-library lexical baseline—not a neural semantic
model. Install the optional dependencies to enable real semantic retrieval:

```bash
pip install -e ".[fast]"

# Build with FastEmbed; --time-window / --max-messages / --rebuild are also supported.
chatscope --embedder fastembed build --export export-a.json

# Query the same FastEmbed index.
chatscope --embedder fastembed query "looking for teammates tonight" --top-k 5

# Or use FastEmbed through the local Web UI.
python -m chatscope.web --embedder fastembed --port 8765
```

Build and query **must use the same embedder**. Switching embedding paths changes the index
fingerprint, so rebuild an existing index explicitly with `--rebuild`.

FastEmbed downloads `BAAI/bge-small-zh-v1.5` the first time it computes vectors. Model weights are
cached under `~/.cache/chatscope/models/` and can be used offline afterwards. If direct Hugging Face
access is restricted, set `HF_ENDPOINT=https://hf-mirror.com` and retry. The download fetches model
weights only; chat text and queries are never sent to a model service.

## Export format

Each JSON file represents one conversation:

```json
{
  "conversation": {"id": "g1", "name": "Weekend crew"},
  "messages": [
    {"id": "m1", "sender": "Alex", "timestamp": 1718000000, "text": "Hike this weekend?"}
  ]
}
```

`timestamp` is a Unix timestamp in seconds. Messages do not need to be sorted in advance. Pass
multiple `--export` arguments to index several conversations.

## Privacy design

- **Your corpus stays local.** The default hashing implementation makes no network requests.
  FastEmbed's explicitly documented first-run model download retrieves weights only; inference on
  both messages and queries happens locally.
- **Network-disabled tests:** `tests/_bootstrap.py` blocks real network calls by default, even when
  API keys are present. The real FastEmbed integration test runs only after explicitly setting
  `CHATSCOPE_TESTS_ALLOW_NETWORK=1`; otherwise it is skipped.
- **Treat indexes as sensitive data.** Embeddings may reveal fragments of source text. `index/`,
  `*.db`, `*.vec`, `logs/`, and `.env` are covered by `.gitignore` and must never be committed.
- **Redacted logs:** logs retain corpus lengths and hash fingerprints rather than raw message text
  (`chatscope/logredact.py`). Original messages appear only in your own query results.
- **Loopback-only Web UI:** the interface has no authentication and intentionally binds to
  `127.0.0.1`. Do not expose it to a network.

## Index fingerprints and format versions

The embedding model name, vector dimensions, and chunking parameters form the `index_fingerprint`
stored in `index.meta`; `INDEX_FORMAT_VERSION` separately tracks the storage format. Hashing and
FastEmbed indexes are deliberately incompatible. Opening an index with a mismatched embedder raises
a clear error instead of silently returning unreliable results. Use `--rebuild` when switching.

## Retrieval pipeline

1. **Recall:** compute cosine similarity between the query and all chunk vectors; keep `top-k × 4`.
2. **Rerank:** add keyword-overlap scoring with a weight of `0.15`, then keep the final top-k.
3. **Display context:** return each hit with its complete source messages, senders, and timestamps.

## Development and tests

```bash
pip install -e ".[dev]"
python -m unittest discover -s tests -v
python -m ruff check .
python -m ruff format --check .
```

- All committed fixtures are invented (`tests/fixtures/`, in the style of 小明 / 小红 / 摸鱼群).
  Real chat exports and their derivatives do not belong in the repository.
- `tests/fixtures/retrieval_gold.json` is the retrieval-quality baseline. Changes to chunking,
  embeddings, recall, or reranking must not reduce Recall@10 in `test_retrieval_quality.py`.
- To regenerate the demo from real model output, install FastEmbed and Pillow, then run
  `python -m tools.make_demo_image`. The script uses only `tests/fixtures/sample_chat.json` and
  writes its disposable index under the ignored `data/` directory.

## Benchmarks

Run the synthetic-data benchmark with:

```bash
python -m tools.benchmark --messages 100000 --queries 20
```

The project's performance budgets for its 4-core reference machine are:

| Metric | Budget |
| --- | ---: |
| Cold index build, 100,000 synthetic messages | < 10 minutes |
| Single-query latency, P95 | < 300 ms |

The P95 target refers to the intended fast enhanced path; the pure standard-library reference path
prioritizes functional correctness. Benchmark numbers are produced from synthetic data only.

## Project layout

```text
chatscope/      Core package: parser / chunking / embedding / store / retrieval / CLI / Web
tests/          Tests, privacy guardrails, and invented fixtures
tools/          Synthetic-data generator, benchmark, and reproducible demo renderer
docs/           Demo image generated from real FastEmbed CLI output
```

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). For security issues, use the private reporting process in
[SECURITY.md](SECURITY.md) rather than opening a public issue.

## License

ChatScope is released under the [MIT License](LICENSE). Copyright © 2026 katsoa-lunta.
