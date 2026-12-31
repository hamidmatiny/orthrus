// Package toolloop: a summary request retried on rate limits (ADR-0044 F17 negative).
package toolloop

import (
	"context"
	"errors"
	"time"

	"github.com/openai/openai-go"
)

func Summarize(ctx context.Context, client openai.Client, text string) (string, error) {
	params := openai.ChatCompletionNewParams{
		Model:    openai.ChatModelGPT4oMini,
		Messages: []openai.ChatCompletionMessageParamUnion{openai.UserMessage("Summarize:\n" + text)},
	}
	var lastErr error
	for attempt := 0; attempt < 4; attempt++ {
		resp, err := client.Chat.Completions.New(ctx, params)
		if err == nil {
			return resp.Choices[0].Message.Content, nil
		}
		lastErr = err
		var apiErr *openai.Error
		if errors.As(err, &apiErr) && apiErr.StatusCode != 429 {
			break
		}
		time.Sleep(time.Duration(attempt+1) * time.Second)
	}
	return "", lastErr
}
