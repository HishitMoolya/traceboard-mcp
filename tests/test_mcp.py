"""Exercise the actual SDK through stdio and Streamable HTTP with no external calls."""
import json
import os
import sys
import unittest

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client
from pydantic import AnyUrl

from traceboard.server import create_server


async def verify(read, write):
    async with ClientSession(read, write) as session:
        hello = await session.initialize()
        assert hello.serverInfo.name == "Traceboard"
        tools = (await session.list_tools()).tools
        examples = {
            "list_repositories": ({}, "repositories"),
            "list_files": ({"repo": "GraphGuard", "tests_only": True}, "paths"),
            "search_code": ({"query": "build_temporal_edges"}, "hits"),
            "inspect_file": ({"repo": "GraphGuard", "path": "graphguard/graph.py"}, "symbols"),
            "trace_imports": ({"repo": "GraphGuard", "path": "graphguard/graph.py"}, "nodes"),
            "plan_change": ({"repo": "GraphGuard", "paths": ["graphguard/graph.py"]}, "candidate_tests"),
            "compare_repositories": ({"left": "GraphGuard", "right": "folio-rag"}, "shared_languages"),
        }
        assert {t.name for t in tools} == set(examples)
        for t in tools:
            assert t.annotations.readOnlyHint and t.outputSchema
            params, key = examples[t.name]
            result = await session.call_tool(t.name, params)
            assert not result.isError and result.structuredContent[key], t.name
            if t.name == "plan_change":
                candidates = {item["path"]: item["chain"] for item in result.structuredContent[key]}
                for path in ("tests/test_graph.py", "tests/test_gnn.py"):
                    assert candidates[path], path
                    for step in candidates[path]:
                        assert "/GraphGuard/blob/" in step["url"], step["url"]
        for invalid in [{"query": "a", "limit": 26}, {"query": ""}, {"query": "a", "repo": "../"}]:
            assert (await session.call_tool("search_code", invalid)).isError
        assert (await session.list_resources()).resources
        assert (await session.list_resource_templates()).resourceTemplates
        for uri, key in [("traceboard://catalog", "names"), ("traceboard://repos/GraphGuard", "commit")]:
            value = await session.read_resource(AnyUrl(uri))
            assert json.loads(value.contents[0].text)[key]
        assert len((await session.list_prompts()).prompts) == 2
        assert (await session.get_prompt("onboard", {"repo": "GraphGuard"})).messages
        assert (await session.get_prompt("review_change", examples["inspect_file"][0])).messages


class ProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def test_stdio(self):
        params = StdioServerParameters(command=sys.executable, args=["-m", "traceboard.server"])
        async with stdio_client(params) as (read, write):
            await verify(read, write)

    async def test_http(self):
        server = create_server()
        app = server.streamable_http_app()
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="http://localhost:8000", trust_env=False) as client:
                for path in ["/", "/healthz", "/app.js", "/style.css"]:
                    self.assertEqual((await client.get(path)).status_code, 200)
                async with streamable_http_client("http://localhost:8000/mcp",
                                                  http_client=client) as (read, write, _):
                    await verify(read, write)
                for header in [{"Origin": "https://unexpected.invalid"}, {"Host": "other.invalid"}]:
                    r = await client.post("/mcp", json={}, headers=header)
                    self.assertIn(r.status_code, (403, 421))
