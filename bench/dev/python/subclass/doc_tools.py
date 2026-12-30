"""Subclasses of smolagents' tool classes, constructed here: tools, not an agent."""

from smolagents import Tool, ToolCollection


class DocSearchTool(Tool):
    name = "doc_search"
    description = "Search the product docs."
    inputs = {"query": {"type": "string", "description": "What to look for."}}
    output_type = "string"

    def __init__(self, index):
        super().__init__()
        self.index = index

    def forward(self, query: str) -> str:
        return "\n".join(self.index.lookup(query)[:3])


class DocTools(ToolCollection):
    def __init__(self, index):
        super().__init__(tools=[DocSearchTool(index)])


def make_doc_tools(index):
    return DocTools(index)
