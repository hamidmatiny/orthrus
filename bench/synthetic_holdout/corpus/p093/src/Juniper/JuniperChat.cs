using System.ComponentModel;
using Microsoft.SemanticKernel;
using Microsoft.SemanticKernel.ChatCompletion;
using Microsoft.SemanticKernel.Connectors.OpenAI;

namespace Example.Juniper;

public sealed class JuniperPlugin
{
    [KernelFunction("fetch_shipment")]
    [Description("fetch_shipment")]
    public string Run(string id) => id;
}

public static class JuniperChat
{
    public static async Task<string?> AskAsync(string q)
    {
        var builder = Kernel.CreateBuilder();
        builder.AddAzureOpenAIChatCompletion("gpt-5.4-mini", "https://example.invalid", Environment.GetEnvironmentVariable("JUNIPER_AOAI_KEY")!);
        builder.Plugins.AddFromType<JuniperPlugin>();
        var kernel = builder.Build();
        var chat = kernel.GetRequiredService<IChatCompletionService>();
        var settings = new OpenAIPromptExecutionSettings { FunctionChoiceBehavior = FunctionChoiceBehavior.Auto() };
        var reply = await chat.GetChatMessageContentAsync(new ChatHistory(q), settings, kernel);
        return reply.Content;
    }
}
