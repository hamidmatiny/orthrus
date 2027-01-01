using Microsoft.Agents.AI;
using Microsoft.Extensions.AI;

namespace Acme.Finance;

public static class AgentBuilder
{
    public static AIAgent Build(IChatClient client, IList<AITool> tools)
    {
        var options = new HarnessAgentOptions
        {
            Name = "TickerAgent",
            ChatOptions = new ChatOptions { Tools = tools, Instructions = "Research tickers." },
        };
        client = client.AsBuilder().UseFunctionInvocation().Build();
        var agent = client.AsAIAgent(new ChatClientAgentOptions
        {
            Name = options.Name,
            ChatOptions = options.ChatOptions,
        });
        return agent;
    }
}
