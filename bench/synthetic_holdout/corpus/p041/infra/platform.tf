resource "aws_bedrockagent_knowledge_base" "drift" {
  name     = "drift-kb"
  role_arn = aws_iam_role.kb.arn
}
