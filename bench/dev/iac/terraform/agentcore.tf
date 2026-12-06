resource "aws_bedrockagentcore_agent_runtime" "research" {
  agent_runtime_name = "research_runtime"
  role_arn           = aws_iam_role.runtime.arn

  agent_runtime_artifact {
    container_configuration {
      container_uri = "${aws_ecr_repository.research.repository_url}:v3"
    }
  }

  network_configuration {
    network_mode = "PUBLIC"
  }

  protocol_configuration {
    server_protocol = "HTTP"
  }
}

resource "aws_bedrockagentcore_gateway" "tools" {
  name            = "research-tools"
  role_arn        = aws_iam_role.runtime.arn
  protocol_type   = "MCP"
  authorizer_type = "AWS_IAM"
}
