package main

import "github.com/modelcontextprotocol/go-sdk/mcp"

func main() {
	srv := mcp.NewServer(&mcp.Implementation{Name: "juniper"}, nil)
	_ = srv
}
