resource "aws_bedrockagent_agent" "xenon" {
  agent_name              = "xenon"
  agent_resource_role_arn = aws_iam_role.xenon.arn
  foundation_model        = "anthropic.claude-sonnet-5-5-v1:0"
}

resource "aws_bedrockagent_agent_action_group" "xenon_actions" {
  action_group_name = "xenon-actions"
  agent_id          = aws_bedrockagent_agent.xenon.agent_id
  agent_version     = "DRAFT"
  function_schema {
    member_functions {
      functions {
        name = "draft_reply"
      }
    }
  }
}
