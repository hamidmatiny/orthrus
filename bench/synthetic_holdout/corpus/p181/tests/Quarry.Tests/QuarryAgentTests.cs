using Microsoft.Agents.AI;
using Microsoft.Extensions.AI;
using Xunit;

public class QuarryAgentTests
{
    static string Noop(string s) => s;

    [Fact]
    public void Builds()
    {
        var agent = new StubChatClient().AsAIAgent(name: "quarry-test", tools: [AIFunctionFactory.Create(Noop)]);
        Assert.NotNull(agent);
    }
}
