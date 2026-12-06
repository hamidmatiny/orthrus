using System.ComponentModel;
using Azure.AI.Projects;
using Azure.Identity;
using Microsoft.Agents.AI;
using Microsoft.Extensions.AI;

namespace Acme.Support;

public static class SupportAgent
{
    [Description("Look up a customer's open tickets.")]
    static string GetOpenTickets([Description("Customer email")] string email) => "2 open tickets";

    [Description("Escalate a ticket to a human.")]
    static string Escalate(string ticketId) => $"escalated {ticketId}";

    public static async Task RunAsync(string question)
    {
        AIAgent agent = new AIProjectClient(new Uri(Environment.GetEnvironmentVariable("FOUNDRY_PROJECT_ENDPOINT")!), new AzureCliCredential())
            .AsAIAgent(
                model: "gpt-5.4-mini",
                instructions: "Help customers with support tickets.",
                name: "SupportAgent",
                tools: [AIFunctionFactory.Create(GetOpenTickets), AIFunctionFactory.Create(Escalate)]);

        Console.WriteLine(await agent.RunAsync(question));
    }
}
