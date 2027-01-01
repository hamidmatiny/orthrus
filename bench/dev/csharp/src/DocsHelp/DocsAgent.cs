using Microsoft.Agents.AI;
using Microsoft.Extensions.AI;
using ModelContextProtocol.Client;

namespace Acme.DocsHelp;

public static class DocsAgent
{
    public static async Task<AIAgent> CreateAsync(IChatClient model, McpClient mcp)
    {
        var mcpTools = await mcp.ListToolsAsync();
        var agent = model.AsHarnessAgent(new HarnessAgentOptions
        {
            Name = "DocsAgent",
            DisableFileMemory = true, DisableAgentSkillsProvider = true, DisableWebSearch = true,
            DisableTodoProvider = true, DisableAgentModeProvider = true,
            ChatOptions = new ChatOptions
            {
                Tools = [.. mcpTools.Cast<AITool>()],
            },
        });
        return agent;
    }
}
