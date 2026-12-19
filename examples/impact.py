"""Run a real MCP client against the bundled GraphGuard demo."""
import asyncio
import sys

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def main(url):
    async with streamable_http_client(url) as (read, write, _):
        async with ClientSession(read, write) as session:
            hello = await session.initialize()
            print(hello.serverInfo.name, hello.protocolVersion)
            search = await session.call_tool("search_code", {"query": "build_temporal_edges"})
            if search.isError or not search.structuredContent["hits"]:
                raise SystemExit("The demo symbol is unavailable on this server")
            hit = search.structuredContent["hits"][0]
            print(hit["name"], hit["url"])
            result = await session.call_tool("plan_change", {
                "repo": hit["repo"], "paths": [hit["path"]]
            })
            if result.isError:
                raise SystemExit(result.content[0].text)
            for test in result.structuredContent["candidate_tests"]:
                print(test["path"])
                for step in test["chain"]:
                    print("  ", step["url"])
            print(result.structuredContent["note"])


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000/mcp"))
