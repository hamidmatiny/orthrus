using Microsoft.Agents.AI;
using Microsoft.Extensions.AI;

namespace Acme.Finance;

public static class SplitBuilder
{
    // Kept for the tools lesson; nothing calls it yet.
    static HarnessAgentOptions ToolOptions(AITool lookup)
    {
        var opts = new HarnessAgentOptions
        {
            ChatOptions = new ChatOptions { Tools = [lookup] },
        };
        return opts;
    }

    // A plain chat agent: its only caller passes options without tools.
    public static AIAgent Chat(IChatClient client, HarnessAgentOptions opts) =>
        client.AsAIAgent(new ChatClientAgentOptions { ChatOptions = opts.ChatOptions });

    public static AIAgent Greeter(IChatClient client) =>
        Chat(client, new HarnessAgentOptions { ChatOptions = new ChatOptions { Instructions = "Greet." } });
}
