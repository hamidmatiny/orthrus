resource "azurerm_cognitive_account" "foundry" {
  name                = "acme-foundry"
  location            = "swedencentral"
  resource_group_name = azurerm_resource_group.ai.name
  kind                = "AIServices"
  sku_name            = "S0"
}
