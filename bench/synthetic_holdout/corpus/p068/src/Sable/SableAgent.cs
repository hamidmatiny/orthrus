using Azure.AI.Projects;
using Azure.Identity;
using Microsoft.Agents.AI;
using Microsoft.Extensions.AI;

namespace Example.Sable;

public static class SableAgent
{
    static string RotateKey(string id) => id;

    public static AIAgent Create(Uri endpoint) =>
        new AIProjectClient(endpoint, new AzureCliCredential())
            .AsAIAgent(
                model: "gpt-5.4-mini",
                instructions: "Handle sable.",
                name: "Sable",
                tools: [AIFunctionFactory.Create(RotateKey)]);
}
