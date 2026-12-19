# Traceboard MCP

**Explore a codebase and trace the impact of a change before opening a pull request.**

Traceboard gives MCP clients a searchable map of public GitHub repositories. Every detected dependency comes with a link to the import at a specific commit. No API key, model download or GitHub access is required to query the included snapshot.

## Quickstart

With Python 3.11 or newer in a virtual environment:

```sh
git clone https://github.com/HishitMoolya/traceboard-mcp.git
cd traceboard-mcp
python -m pip install .
traceboard --http
```

Open [the playground](http://127.0.0.1:8000) or connect your MCP client to `http://127.0.0.1:8000/mcp`. Run `traceboard` without flags for stdio.
