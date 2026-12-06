resource "aws_bedrockagent_knowledge_base" "vertex" {
  name     = "vertex-kb"
  role_arn = aws_iam_role.kb.arn
}
