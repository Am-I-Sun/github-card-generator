import asyncio
import os
import sys
import traceback
from google.adk.tools.mcp_tool.mcp_toolset import MCPToolset, StdioConnectionParams

async def main():
    from google.adk.tools.mcp_tool.mcp_toolset import MCPToolset, StdioConnectionParams, StdioServerParameters
    server_script = os.path.abspath("mcp_server.py")
    params = StdioConnectionParams(
        server_params=StdioServerParameters(
            command=sys.executable,
            args=[server_script],
            env={**os.environ}
        )
    )
    t = MCPToolset(connection_params=params)
    try:
        print("Loading toolset...")
        await t.load()
        print("Toolset loaded successfully!")
        tools = await t.list_tools()
        print(f"Tools found: {[tool.name for tool in tools]}")
    except Exception as e:
        print(f"Failed with error: {e}")
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(main())
