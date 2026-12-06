resource "azurerm_cognitive_account" "vertex" {
  name     = "vertex-ai"
  kind     = "AIServices"
  sku_name = "S0"
}
