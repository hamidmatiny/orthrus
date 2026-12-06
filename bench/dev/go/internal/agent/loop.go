package agent

import (
	"context"
	"encoding/json"

	"github.com/openai/openai-go/v4"
	"github.com/openai/openai-go/v4/responses"
)

var lookupTool = responses.ToolUnionParam{OfFunction: &responses.FunctionToolParam{
	Name:        "lookup_customer",
	Description: openai.String("Look up a customer record"),
	Parameters:  map[string]any{"type": "object", "properties": map[string]any{"email": map[string]any{"type": "string"}}},
}}

func lookupCustomer(args string) string {
	var in struct{ Email string }
	_ = json.Unmarshal([]byte(args), &in)
	return `{"plan":"pro"}`
}

// Run loops until the model stops calling tools.
func Run(ctx context.Context, client openai.Client, question string) (string, error) {
	input := responses.ResponseNewParamsInputUnion{OfString: openai.String(question)}
	var previous string
	for i := 0; i < 8; i++ {
		resp, err := client.Responses.New(ctx, responses.ResponseNewParams{
			Model:              openai.ChatModelGPT6_2Sol,
			Input:              input,
			Tools:              []responses.ToolUnionParam{lookupTool},
			PreviousResponseID: openai.String(previous),
		})
		if err != nil {
			return "", err
		}
		previous = resp.ID
		var outputs []responses.ResponseInputItemUnionParam
		for _, item := range resp.Output {
			if item.Type == "function_call" {
				call := item.AsFunctionCall()
				outputs = append(outputs, responses.ResponseInputItemUnionParam{
					OfFunctionCallOutput: &responses.ResponseInputItemFunctionCallOutputParam{
						CallID: call.CallID,
						Output: responses.ResponseInputItemFunctionCallOutputOutputUnionParam{OfString: openai.String(lookupCustomer(call.Arguments))},
					},
				})
			}
		}
		if len(outputs) == 0 {
			return resp.OutputText(), nil
		}
		input = responses.ResponseNewParamsInputUnion{OfInputItemList: outputs}
	}
	return "", nil
}
