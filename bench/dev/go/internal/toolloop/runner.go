// Package toolloop answers questions about a repository with a model that asks for tools
// (ADR-0044 F17 positive).
package toolloop

import (
	"context"
	"encoding/json"

	"github.com/anthropics/anthropic-sdk-go"
)

type Registry interface {
	Specs() []anthropic.ToolUnionParam
	Run(ctx context.Context, name string, input json.RawMessage) (string, error)
}

type Runner struct {
	Client anthropic.Client
	Reg    Registry
}

func (r *Runner) request(history []anthropic.MessageParam) anthropic.MessageNewParams {
	return anthropic.MessageNewParams{
		Model:     anthropic.ModelClaudeSonnet4_5,
		MaxTokens: 2048,
		Messages:  history,
		Tools:     r.Reg.Specs(),
	}
}

func (r *Runner) Ask(ctx context.Context, question string) (string, error) {
	history := []anthropic.MessageParam{anthropic.NewUserMessage(anthropic.NewTextBlock(question))}
	for step := 0; step < 12; step++ {
		msg, err := r.Client.Messages.New(ctx, r.request(history))
		if err != nil {
			return "", err
		}
		history = append(history, msg.ToParam())
		var replies []anthropic.ContentBlockParamUnion
		for _, block := range msg.Content {
			if block.Type != "tool_use" {
				continue
			}
			out, runErr := r.Reg.Run(ctx, block.Name, block.Input)
			if runErr != nil {
				out = runErr.Error()
			}
			replies = append(replies, anthropic.NewToolResultBlock(block.ID, out, runErr != nil))
		}
		if len(replies) == 0 {
			return msg.Content[0].Text, nil
		}
		history = append(history, anthropic.NewUserMessage(replies...))
	}
	return "", nil
}
