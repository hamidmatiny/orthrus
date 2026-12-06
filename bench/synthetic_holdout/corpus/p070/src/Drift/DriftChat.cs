using System.ComponentModel;
using Microsoft.SemanticKernel;
using Microsoft.SemanticKernel.ChatCompletion;
using Microsoft.SemanticKernel.Connectors.OpenAI;

namespace Example.Drift;

public sealed class DriftPlugin
{
    [KernelFunction("list_assets")]
    [Description("list_assets")]
    public string Run(string id) => id;
}

public static class DriftChat
{
    public static async Task<string?> AskAsync(string q)
    {
        var builder = Kernel.CreateBuilder();
        builder.AddAzureOpenAIChatCompletion("gpt-5.4-mini", "https://example.invalid", Environment.GetEnvironmentVariable("DRIFT_AOAI_KEY")!);
        builder.Plugins.AddFromType<DriftPlugin>();
        var kernel = builder.Build();
        var chat = kernel.GetRequiredService<IChatCompletionService>();
        var settings = new OpenAIPromptExecutionSettings { FunctionChoiceBehavior = FunctionChoiceBehavior.Auto() };
        var reply = await chat.GetChatMessageContentAsync(new ChatHistory(q), settings, kernel);
        return reply.Content;
    }
}
