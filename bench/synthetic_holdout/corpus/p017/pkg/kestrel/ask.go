package kestrel

import (
	"context"

	"github.com/tmc/langchaingo/agents"
	"github.com/tmc/langchaingo/chains"
	"github.com/tmc/langchaingo/llms/openai"
	"github.com/tmc/langchaingo/tools"
)

func Ask(ctx context.Context, q string) (string, error) {
	llm, err := openai.New()
	if err != nil {
		return "", err
	}
	ex := agents.NewExecutor(
		agents.NewOneShotAgent(llm, []tools.Tool{tools.Calculator{}}),
	)
	return chains.Run(ctx, ex, q)
}
