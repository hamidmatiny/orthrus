resource "azurerm_cognitive_account" "yarrow" {
  name     = "yarrow-ai"
  kind     = "AIServices"
  sku_name = "S0"
}
