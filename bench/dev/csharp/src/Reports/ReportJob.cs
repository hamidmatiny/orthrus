using Microsoft.SemanticKernel;

namespace Acme.Reports;

public static class ReportJob
{
    // Calls one plugin function directly; the model never chooses or runs tools.
    public static async Task<string> RunAsync(Kernel kernel)
    {
        kernel.Plugins.AddFromType<Acme.Orders.OrderPlugin>("Orders");
        var result = await kernel.InvokeAsync("Orders", "get_cart");
        return result.ToString();
    }
}
