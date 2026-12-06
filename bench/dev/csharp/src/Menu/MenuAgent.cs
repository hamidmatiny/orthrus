using Microsoft.SemanticKernel;
using Microsoft.SemanticKernel.Agents;
using Microsoft.SemanticKernel.Connectors.OpenAI;

namespace Acme.Menu;

public static class MenuAgent
{
    /// <summary>
    /// Builds the menu agent. Usage: <c>new ChatCompletionAgent { Name = "Example", Kernel = k }</c>.
    /// </summary>
    public static ChatCompletionAgent Build()
    {
        IKernelBuilder builder = Kernel.CreateBuilder();
        builder.AddAzureOpenAIChatCompletion(
            "gpt-5.4-mini",
            Environment.GetEnvironmentVariable("AZURE_OPENAI_ENDPOINT")!,
            Environment.GetEnvironmentVariable("MENU_OPENAI_KEY")!);
        builder.Plugins.AddFromType<Acme.Orders.OrderPlugin>("Orders");
        Kernel kernel = builder.Build();

        return new ChatCompletionAgent
        {
            Name = "MenuAgent",
            Instructions = "Answer menu questions and place orders.",
            Kernel = kernel,
            Arguments = new KernelArguments(new OpenAIPromptExecutionSettings
            {
                FunctionChoiceBehavior = FunctionChoiceBehavior.Auto()
            }),
        };
    }
}
