resource "google_vertex_ai_reasoning_engine" "quarry" {
  display_name = "quarry"
  region       = "us-central1"
  spec {
    agent_framework = "google-adk"
  }
}
