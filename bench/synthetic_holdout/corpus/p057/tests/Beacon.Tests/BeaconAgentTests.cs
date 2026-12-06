using Microsoft.Agents.AI;
using Microsoft.Extensions.AI;
using Xunit;

public class BeaconAgentTests
{
    static string Noop(string s) => s;

    [Fact]
    public void Builds()
    {
        var agent = new StubChatClient().AsAIAgent(name: "beacon-test", tools: [AIFunctionFactory.Create(Noop)]);
        Assert.NotNull(agent);
    }
}
