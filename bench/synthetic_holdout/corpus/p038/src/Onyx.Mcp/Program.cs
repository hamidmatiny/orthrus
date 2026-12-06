using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;

// onyx MCP server
var host = Host.CreateApplicationBuilder(args);
host.Services.AddMcpServer().WithStdioServerTransport().WithToolsFromAssembly();
await host.Build().RunAsync();
