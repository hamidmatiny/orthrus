resource "google_vertex_ai_reasoning_engine" "concierge" {
  display_name = "concierge"
  region       = "europe-west4"

  spec {
    agent_framework = "google-adk"
    service_account = google_service_account.concierge.email
    package_spec {
      pickle_object_gcs_uri = "gs://acme-agents/concierge/agent.pkl"
      python_version        = "3.12"
    }
  }
}
