resource "google_vertex_ai_reasoning_engine" "garnet" {
  display_name = "garnet"
  region       = "us-central1"
  spec {
    agent_framework = "langchain"
  }
}
