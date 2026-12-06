from mcp.server.fastmcp import FastMCP

server = FastMCP("rivet")


@server.tool()
def tag_document(target: str) -> str:
    return target


if __name__ == "__main__":
    server.run()
