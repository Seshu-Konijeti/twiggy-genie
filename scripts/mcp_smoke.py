"""Real MCP client check. Usage: python -m scripts.mcp_smoke http://localhost:8000/mcp <token>"""
import asyncio, sys
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

async def main(url, token):
    async with streamablehttp_client(url, headers={"Authorization": f"Bearer {token}"}) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = await s.list_tools()
            print("tools:", sorted(t.name for t in tools.tools))
            res = await s.call_tool("search_restaurants", {})
            print("search ->", (res.structuredContent or {}).get("restaurants", [])[:1])

asyncio.run(main(sys.argv[1], sys.argv[2]))
