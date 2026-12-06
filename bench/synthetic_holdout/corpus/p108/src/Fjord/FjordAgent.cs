using Azure.AI.Projects;
using Azure.Identity;
using Microsoft.Agents.AI;
using Microsoft.Extensions.AI;

namespace Example.Fjord;

public static class FjordAgent
{
    static string FetchShipment(string id) => id;

    public static AIAgent Create(Uri endpoint) =>
        new AIProjectClient(endpoint, new AzureCliCredential())
            .AsAIAgent(
                model: "gpt-5.4-mini",
                instructions: "Handle fjord.",
                name: "Fjord",
                tools: [AIFunctionFactory.Create(FetchShipment)]);
}
