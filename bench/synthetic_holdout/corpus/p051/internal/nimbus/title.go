package nimbus

import (
	"context"

	"github.com/openai/openai-go/v4"
	"github.com/openai/openai-go/v4/responses"
)

func Title(ctx context.Context, c openai.Client, s string) (string, error) {
	r, err := c.Responses.New(ctx, responses.ResponseNewParams{Model: openai.ChatModelGPT6_2Sol, Input: responses.ResponseNewParamsInputUnion{OfString: openai.String(s)}})
	if err != nil {
		return "", err
	}
	return r.OutputText(), nil
}
