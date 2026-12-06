package chains

import (
	"context"

	"github.com/tmc/langchaingo/agents"
	"github.com/tmc/langchaingo/chains"
	"github.com/tmc/langchaingo/llms/openai"
	"github.com/tmc/langchaingo/tools"
)

// Answer runs a one-shot agent with a calculator and a search tool.
func Answer(ctx context.Context, question string) (string, error) {
	llm, err := openai.New()
	if err != nil {
		return "", err
	}
	agentTools := []tools.Tool{tools.Calculator{}, tools.SerpAPI{}}
	executor := agents.NewExecutor(agents.NewOneShotAgent(llm, agentTools))
	return chains.Run(ctx, executor, question)
}
