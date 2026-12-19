# How Traceboard answers a change review

## Two separate lifecycles

```mermaid
flowchart TD
  G[Public GitHub account] --> C[Resolve revision per repository]
  C --> P[Extract symbols and local imports]
  P --> S[(Versioned JSON snapshot)]
  S --> I[Validate and build in-memory index]
  I --> R[Rank definitions]
  I --> D[Traverse reverse imports]
  I --> F[Inspect files and compare repos]
  R --> M[FastMCP]
  D --> M
  F --> M
  M --> H[Streamable HTTP]
  M --> T[stdio]
  H --> B[Browser playground]
  H --> A[MCP clients]
  T --> A
```

**Build time.** The [indexer](../traceboard/indexer.py) resolves each repository's default branch once. The tree and raw file reads use the resulting commit. The included demo was assembled from GitHub at those public revisions with the same extraction functions. The CLI resolves new revisions on each run. Files are analyzed as data without importing modules, running installers or executing repo code.

**Query time.** The [engine](../traceboard/engine.py) validates each stored path, commit and edge location, then builds the reverse adjacency map and search statistics once. Client input selects existing entries. A tool cannot supply a filesystem path to open, URL to fetch or command to execute.

## Ranking

The query tokenizer splits camelCase and underscores. Each search record consists of a file, function, class or Markdown heading. Its label receives extra weight relative to its path and language. The ranker uses BM25 with k₁ = 1.2 and b = 0.75, scales by the fraction of unique query terms matched and adds a bonus for an exact label match. Repository and kind filters restrict candidates. Ties sort by repository, path and line.

The engine scans all records for each query. This is intentional for the 735-record demo. A larger installation could move candidate selection into a persistent inverted index while retaining the same citation format. Scores order matches within a query. They are not probabilities. This is lexical search over metadata, so a question about semantics that never appear in names or paths can have no useful match.

## Change analysis

An edge points from the importing file to the imported file. Its line number belongs to the **importer**, even when following edges backwards. Within one repository, breadth-first search visits each file once, terminates on cycles and keeps one shortest path per reachable file. Traversal takes O(V + E) work for a fixed depth cap. Change planning repeats the traversal for each selected file and keeps the shortest evidence chain per candidate test.

For example, this is a complete MCP request after initialization.

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "method": "tools/call",
  "params": {
    "name": "plan_change",
    "arguments": {
      "repo": "GraphGuard",
      "paths": ["graphguard/graph.py"],
      "depth": 3
    }
  }
}
```

The response includes `dependent_count`, `candidate_tests`, `test_count` and the ordered import steps behind each candidate. For large results, planning returns the first 50 affected paths and 12 tests. Use `trace_imports` with pagination for a single root. A missing path through the graph is inconclusive.

## Limits worth knowing

| Area | Boundary |
| --- | --- |
| Python | AST declarations, basic absolute and relative imports, repository-root and selected src-layout modules. Aliases, runtime imports and package initialization effects can be missed. |
| JavaScript and TypeScript | Single-line pattern matching for common declarations and relative import forms. Bundler aliases, multiline declarations, comments and string literals can cause misses or false positives. |
| Documentation | Selected Markdown headings. No search over paragraphs, strings, comments or function bodies. |
| Tests | Detected from conventions such as a tests folder. Helpers and fixture files can be counted. No tests from indexed repositories are executed. |
| Refresh | The CLI limits repository listing to five pages, rejects truncated trees, and limits each repository to 300 eligible files up to 256,000 bytes per file. Anonymous API rate limits can stop a rebuild. Publication is manual. |
| Trust | Treat file names, headings and prompt inputs as untrusted. Inspect links before acting. Citations can stop working if upstream access changes. |

## Operating the server

The browser uses the same `initialize`, `tools/list` and `tools/call` operations as other clients. The endpoint is stateless and returns JSON. It accepts requests up to 64 KiB. The server binds to loopback by default. On Render, the service uses the provided port and hostname. For another reverse proxy, set `TRACEBOARD_HOST` to the external hostname without a scheme, and terminate TLS at the proxy. The browser playground uses the same origin as the server.

The demo is public, unauthenticated and read-only. Avoid sending secrets. Before adapting it for internal data, add authentication, authorization, per-tenant isolation, edge rate limits and a retention policy. Do not publish a sensitive index in Git history.

The deployment checks `/healthz`. A failed index validation stops startup. The builder writes through a temporary file and replaces the output only after successful collection. Restart the process after replacing an index.

## Verification

```sh
python -m unittest discover -s tests -v
python -m pip install playwright
python tests/browser.py
```

The browser check requires a local Chrome or Chromium installation. Set `CHROME_BIN` if it is outside the usual search path. It starts an isolated loopback server, runs all seven tools, checks the raw results and verifies the mobile viewport. The CI workflow also checks that the installed wheel includes the web assets outside the source directory.
