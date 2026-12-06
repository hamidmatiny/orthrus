"""An MCP server that exposes inventory lookups as tools. It is a tool provider, not an agent."""

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("inventory")


@mcp.tool()
def stock_level(sku: str) -> int:
    """Return units in stock for a SKU."""
    return 12


if __name__ == "__main__":
    mcp.run()
