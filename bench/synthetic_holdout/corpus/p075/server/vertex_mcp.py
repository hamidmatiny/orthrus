from mcp.server.fastmcp import FastMCP

server = FastMCP("vertex")


@server.tool()
def export_report(target: str) -> str:
    return target


if __name__ == "__main__":
    server.run()
