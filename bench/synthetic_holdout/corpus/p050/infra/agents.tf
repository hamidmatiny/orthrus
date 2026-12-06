resource "aws_bedrockagent_agent" "willow" {
  agent_name              = "willow"
  agent_resource_role_arn = aws_iam_role.willow.arn
  foundation_model        = "anthropic.claude-sonnet-5-5-v1:0"
}

resource "aws_bedrockagent_agent_action_group" "willow_actions" {
  action_group_name = "willow-actions"
  agent_id          = aws_bedrockagent_agent.willow.agent_id
  agent_version     = "DRAFT"
  function_schema {
    member_functions {
      functions {
        name = "reserve_slot"
      }
    }
  }
}
