using Azure.AI.Projects;
using Azure.Identity;
using Microsoft.Agents.AI;
using Microsoft.Extensions.AI;

namespace Example.Umber;

public static class UmberAgent
{
    static string TagDocument(string id) => id;

    public static AIAgent Create(Uri endpoint) =>
        new AIProjectClient(endpoint, new AzureCliCredential())
            .AsAIAgent(
                model: "gpt-5.4-mini",
                instructions: "Handle umber.",
                name: "Umber");
}
