# Traceboard MCP

[![Verify](https://github.com/HishitMoolya/traceboard-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/HishitMoolya/traceboard-mcp/actions/workflows/ci.yml)
![Python 3.11–3.13](https://img.shields.io/badge/Python-3.11%E2%80%933.13-4144ae)
![MCP](https://img.shields.io/badge/MCP-stdio%20%2B%20Streamable%20HTTP-116a56)

Traceboard finds tests that may be affected by a Python change. Its read-only MCP tools trace imports back to a specific GitHub revision, so a reviewer can inspect the evidence behind each suggestion.

[**Open the live playground ↗**](https://traceboard-mcp.onrender.com/) · [Connect a client](#connect-a-client) · [Architecture](docs/architecture.md) · [Run locally](#quickstart)

The browser is an MCP client. It discovers the server's tools, calls them over Streamable HTTP and displays their structured results. Switch to **JSON** to inspect the arguments and response. The free instance may take a minute to wake up.

[![Local playground showing a search for temporal edges with linked GitHub results](docs/playground.png)](https://traceboard-mcp.onrender.com/)

## A one-minute code review

1. Open **Search code** and search for `temporal edges`. The first match is [build_temporal_edges at line 9](https://github.com/HishitMoolya/GraphGuard/blob/3c9a41c1541b031618f3d30989766fcce128dab1/graphguard/graph.py#L9).
2. Select **Plan a change**. The demo starts with `GraphGuard` and `graphguard/graph.py`. Four files import it, including [test_gnn.py](https://github.com/HishitMoolya/GraphGuard/blob/3c9a41c1541b031618f3d30989766fcce128dab1/tests/test_gnn.py#L4) and [test_graph.py](https://github.com/HishitMoolya/GraphGuard/blob/3c9a41c1541b031618f3d30989766fcce128dab1/tests/test_graph.py#L3).
3. Open **Trace imports**. Change the direction to `dependencies` and run it again. The graph module itself imports [graphguard/data.py](https://github.com/HishitMoolya/GraphGuard/blob/3c9a41c1541b031618f3d30989766fcce128dab1/graphguard/graph.py#L6).

Every link above points to the same revision. The results identify candidate tests. They cannot prove coverage or predict which tests will fail.

### Reproduce the review from a terminal

After [installing the package](#quickstart), run the included client against the public snapshot.

```sh
python examples/impact.py https://traceboard-mcp.onrender.com/mcp
```

Look for `tests/test_graph.py` and `tests/test_gnn.py`. Each path has a chain of source links. The [transport tests](tests/test_mcp.py) check both candidates against the bundled revision without network access.

## Connect a client

**Remote** · Add this URL as a Streamable HTTP server in an MCP client. No credentials are required.

```text
https://traceboard-mcp.onrender.com/mcp
```

**Local** · With [uv](https://docs.astral.sh/uv/) installed, add the following to a client that supports the `mcpServers` configuration format. This downloads and runs the server on your machine.

```json
{
  "mcpServers": {
    "traceboard": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/HishitMoolya/traceboard-mcp.git",
        "traceboard"
      ]
    }
  }
}
```

Try asking your assistant *“Trace the impact of changing app/forecasting.py in foregrid-sales-intelligence. Show the shortest import path to each affected test and cite the source. What could the analysis miss?”*

## Quickstart

Use Python 3.11–3.13 in a virtual environment.

```sh
git clone https://github.com/HishitMoolya/traceboard-mcp.git
cd traceboard-mcp
python -m pip install .
python -m unittest discover -s tests -v
traceboard --http
```

Visit [the local playground](http://127.0.0.1:8000). In a second terminal with the same environment active, run `python examples/impact.py` for a real search → change plan → source link workflow. The [example client](examples/impact.py) also accepts the remote MCP URL as its first argument.

Run `traceboard` without flags for stdio. For Docker, use `docker build -t traceboard .` followed by `docker run --rm -p 127.0.0.1:8000:8000 traceboard`.

## MCP interface

| Tool | Useful for |
| --- | --- |
| `list_repositories` | Discover exact project names, revisions and language counts |
| `list_files` | Find paths by prefix or list test files |
| `search_code` | Rank definitions, paths and documentation headings across projects |
| `inspect_file` | Read a file outline with declaration and import locations |
| `trace_imports` | Traverse the local import graph in either direction, up to five hops |
| `plan_change` | Combine up to eight changed paths and deduplicate candidate tests |
| `compare_repositories` | Compare indexed languages, test files, symbols and imports |

**Resources** · `traceboard://catalog` and `traceboard://repos/{repo}`

**Prompts** · `onboard(repo)` and `review_change(repo, path)`

## What the demo indexes

The [bundled snapshot](traceboard/snapshot.json) describes eight public repositories at build time, including six codebases, a README-only repository and an empty repository. It contains **106 indexed files, 629 declarations and headings, and 84 resolved imports**. No credentials, model downloads or GitHub requests are needed at query time.

The index stores paths, names, headings and line numbers. It excludes source bodies and private repositories. It does not follow moving branches. A later change in repository visibility does not retract metadata already published in this snapshot.

### Build a different snapshot

```sh
traceboard-index HishitMoolya --skip traceboard-mcp --output local.json
traceboard --http --index local.json
```

Replace the account name with another public GitHub user to explore their repositories. The separate builder uses anonymous GitHub endpoints and may encounter rate limits. Inspect the generated file before publishing it. Keep the bundled snapshot for the regression tests.

## Engineering notes

- [Architecture and limitations](docs/architecture.md) covers ranking, graph traversal, reproducibility and trust boundaries.
- [Tests](tests/) exercise both transports using the official Python SDK, malformed inputs, graph cycles, ranking examples, public-only ingestion and the browser interface.
- [Render blueprint](render.yaml) runs the test suite before starting the web service. [Health check](https://traceboard-mcp.onrender.com/healthz) reports readiness and index counts.

Built by [Hishit Moolya](https://github.com/HishitMoolya).
