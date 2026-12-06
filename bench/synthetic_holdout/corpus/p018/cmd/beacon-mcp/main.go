package main

import (
	"github.com/mark3labs/mcp-go/mcp"
	"github.com/mark3labs/mcp-go/server"
)

func main() {
	srv := server.NewMCPServer("beacon", "0.1.0")
	srv.AddTool(mcp.NewTool("export_report"), nil)
	_ = server.ServeStdio(srv)
}
