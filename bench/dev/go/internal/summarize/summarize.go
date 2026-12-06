package summarize

import (
	"context"

	"github.com/openai/openai-go/v4"
	"github.com/openai/openai-go/v4/responses"
)

// Summarize makes one call with no tools.
func Summarize(ctx context.Context, client openai.Client, text string) (string, error) {
	resp, err := client.Responses.New(ctx, responses.ResponseNewParams{
		Model: openai.ChatModelGPT6_2Sol,
		Input: responses.ResponseNewParamsInputUnion{OfString: openai.String("Summarise: " + text)},
	})
	if err != nil {
		return "", err
	}
	return resp.OutputText(), nil
}
