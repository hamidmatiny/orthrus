using Microsoft.Agents.AI;
using Microsoft.Extensions.AI;

namespace Acme.Files;

public static class FileAgent
{
    public static AIAgent Create(IChatClient chatClient, string workingDirectory) =>
        chatClient.AsHarnessAgent(new HarnessAgentOptions
        {
            DisableAgentModeProvider = true,
            DisableFileMemory = true,
            DisableTodoProvider = true,
            DisableAgentSkillsProvider = true,
            DisableWebSearch = true,
            FileAccessStore = new FileSystemAgentFileStore(workingDirectory),
            ChatOptions = new ChatOptions { Instructions = "Summarise holdings.csv." },
        });
}
