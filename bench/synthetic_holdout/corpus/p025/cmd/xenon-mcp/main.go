package main

import (
	"github.com/mark3labs/mcp-go/mcp"
	"github.com/mark3labs/mcp-go/server"
)

func main() {
	srv := server.NewMCPServer("xenon", "0.1.0")
	srv.AddTool(mcp.NewTool("reserve_slot"), nil)
	_ = server.ServeStdio(srv)
}
