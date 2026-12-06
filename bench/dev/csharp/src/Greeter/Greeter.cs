using Azure.AI.Projects;
using Azure.Identity;
using Microsoft.Agents.AI;

namespace Acme.Greeter;

public static class Greeter
{
    // No tools: answers greetings only.
    public static AIAgent Create(Uri endpoint) =>
        new AIProjectClient(endpoint, new AzureCliCredential())
            .AsAIAgent(model: "gpt-5.4-mini", instructions: "Greet visitors politely.", name: "Greeter");
}
