using Microsoft.Agents.AI;
using Microsoft.Extensions.AI;

namespace Acme.Chat;

public static class PlainChat
{
    // Built-ins off and an empty tool list: a chat wrapper, not an agent.
    public static AIAgent Concierge(IChatClient client) =>
        client.AsHarnessAgent(new HarnessAgentOptions
        {
            DisableFileMemory = true, DisableTodoProvider = true, DisableAgentSkillsProvider = true,
            DisableAgentModeProvider = true, DisableWebSearch = true,
            ChatOptions = new ChatOptions { Tools = new List<AITool>() },
        });

    public static AIAgent Translator(IChatClient client) =>
        client.AsHarnessAgent(new HarnessAgentOptions
        {
            DisableFileMemory = true, DisableTodoProvider = true, DisableAgentSkillsProvider = true,
            DisableAgentModeProvider = true, DisableWebSearch = true,
            ChatOptions = new ChatOptions { Tools = [] },
        });
}
