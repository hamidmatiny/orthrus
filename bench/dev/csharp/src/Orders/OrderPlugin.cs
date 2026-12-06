using System.ComponentModel;
using Microsoft.SemanticKernel;

namespace Acme.Orders;

public sealed class OrderPlugin
{
    [KernelFunction("get_cart")]
    [Description("Returns the items in the user's cart.")]
    public string GetCart() => "2 x pizza";

    [KernelFunction("place_order")]
    [Description("Places the order for the current cart.")]
    public string PlaceOrder() => "order placed";
}
