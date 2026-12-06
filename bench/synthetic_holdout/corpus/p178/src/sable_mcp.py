from mcp.server.fastmcp import FastMCP

server = FastMCP("sable")


@server.tool()
def translate_text(target: str) -> str:
    return target


if __name__ == "__main__":
    server.run()
