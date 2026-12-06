using System.ComponentModel;
using Microsoft.SemanticKernel;
using Microsoft.SemanticKernel.ChatCompletion;
using Microsoft.SemanticKernel.Connectors.OpenAI;

namespace Example.Zephyr;

public sealed class ZephyrPlugin
{
    [KernelFunction("measure_latency")]
    [Description("measure_latency")]
    public string Run(string id) => id;
}

public static class ZephyrChat
{
    public static async Task<string?> AskAsync(string q)
    {
        var builder = Kernel.CreateBuilder();
        builder.AddAzureOpenAIChatCompletion("gpt-5.4-mini", "https://example.invalid", Environment.GetEnvironmentVariable("ZEPHYR_AOAI_KEY")!);
        builder.Plugins.AddFromType<ZephyrPlugin>();
        var kernel = builder.Build();
        var chat = kernel.GetRequiredService<IChatCompletionService>();
        var settings = new OpenAIPromptExecutionSettings { FunctionChoiceBehavior = FunctionChoiceBehavior.Auto() };
        var reply = await chat.GetChatMessageContentAsync(new ChatHistory(q), settings, kernel);
        return reply.Content;
    }
}
