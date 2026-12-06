using Microsoft.Agents.AI;
using Microsoft.Extensions.AI;
using Xunit;

public class SupportAgentTests
{
    static string Echo(string s) => s;

    [Fact]
    public void BuildsAgentWithTools()
    {
        AIAgent agent = new FakeChatClient().AsAIAgent(instructions: "test", tools: [AIFunctionFactory.Create(Echo)]);
        Assert.NotNull(agent);
    }
}
