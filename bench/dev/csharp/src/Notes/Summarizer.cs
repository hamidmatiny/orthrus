using Microsoft.SemanticKernel;
using Microsoft.SemanticKernel.Agents;

namespace Acme.Notes;

public static class Summarizer
{
    public static ChatCompletionAgent Create(Kernel kernel) =>
        new()
        {
            Name = "SummarizationAgent",
            Instructions = "Summarize user input",
            Kernel = kernel,
        };
}
