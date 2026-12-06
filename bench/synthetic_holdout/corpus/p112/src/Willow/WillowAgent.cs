using Azure.AI.Projects;
using Azure.Identity;
using Microsoft.Agents.AI;
using Microsoft.Extensions.AI;

namespace Example.Willow;

public static class WillowAgent
{
    static string TranslateText(string id) => id;

    public static AIAgent Create(Uri endpoint) =>
        new AIProjectClient(endpoint, new AzureCliCredential())
            .AsAIAgent(
                model: "gpt-5.4-mini",
                instructions: "Handle willow.",
                name: "Willow");
}
