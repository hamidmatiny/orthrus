using Microsoft.SemanticKernel;
using Microsoft.SemanticKernel.ChatCompletion;
using Microsoft.SemanticKernel.Connectors.OpenAI;

namespace Acme.Orders;

public static class Program
{
    public static async Task Main()
    {
        IKernelBuilder builder = Kernel.CreateBuilder();
        builder.AddAzureOpenAIChatCompletion(
            "gpt-5.4-mini",
            Environment.GetEnvironmentVariable("AZURE_OPENAI_ENDPOINT")!,
            Environment.GetEnvironmentVariable("AZURE_OPENAI_API_KEY")!);
        builder.Plugins.AddFromType<OrderPlugin>("Orders");
        Kernel kernel = builder.Build();

        var chat = kernel.GetRequiredService<IChatCompletionService>();
        var history = new ChatHistory("You take pizza orders.");
        history.AddUserMessage("Order what's in my cart.");

        OpenAIPromptExecutionSettings settings = new()
        {
            FunctionChoiceBehavior = FunctionChoiceBehavior.Auto()
        };
        var reply = await chat.GetChatMessageContentAsync(history, executionSettings: settings, kernel: kernel);
        Console.WriteLine(reply.Content);
    }
}
