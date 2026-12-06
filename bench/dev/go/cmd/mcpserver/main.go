// Command mcpserver exposes billing lookups over MCP. It provides tools; it is not an agent.
package main

import (
	"context"

	"github.com/mark3labs/mcp-go/mcp"
	"github.com/mark3labs/mcp-go/server"
)

func main() {
	s := server.NewMCPServer("billing", "1.0.0")
	s.AddTool(mcp.NewTool("invoice_total", mcp.WithDescription("Total of an invoice")),
		func(ctx context.Context, req mcp.CallToolRequest) (*mcp.CallToolResult, error) {
			return mcp.NewToolResultText("42.00"), nil
		})
	_ = server.ServeStdio(s)
}
