using Microsoft.Agents.AI;
using Microsoft.Extensions.AI;

namespace Acme.Workflow;

public static class ReviewAgents
{
    public static AIAgent CreateMain(IChatClient client, ReviewWorkflow workflow) =>
        new LoggingChatClient(client).AsHarnessAgent(new HarnessAgentOptions
        {
            Name = "ReviewMain",
            DisableFileMemory = true,
            DisableTodoProvider = true,
            DisableAgentSkillsProvider = true,
            DisableAgentModeProvider = true,
            DisableWebSearch = true,
            ChatOptions = new ChatOptions
            {
                Tools = workflow.CreateTools().ToList(),
                Instructions = "Research, draft, then review. Call finish when done.",
            },
        });
}
