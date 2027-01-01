// Package providers: ADR-0050 fixture, a tool loop on Zhipu's GLM through its OpenAI-compatible API.
package providers

import (
	"context"
	"encoding/json"

	"github.com/openai/openai-go/v4"
	"github.com/openai/openai-go/v4/option"
	"github.com/openai/openai-go/v4/responses"
)

var weatherTool = responses.ToolUnionParam{OfFunction: &responses.FunctionToolParam{
	Name:        "get_weather",
	Description: openai.String("Get the weather for a city"),
	Parameters:  map[string]any{"type": "object", "properties": map[string]any{"city": map[string]any{"type": "string"}}},
}}

func getWeather(args string) string {
	var in struct{ City string }
	_ = json.Unmarshal([]byte(args), &in)
	return `{"sky":"clear"}`
}

// Ask loops until the model stops calling tools.
func Ask(ctx context.Context, question string) (string, error) {
	client := openai.NewClient(option.WithBaseURL("https://open.bigmodel.cn/api/paas/v4/"))
	input := responses.ResponseNewParamsInputUnion{OfString: openai.String(question)}
	var previous string
	for i := 0; i < 8; i++ {
		resp, err := client.Responses.New(ctx, responses.ResponseNewParams{
			Model:              "glm-5.4",
			Input:              input,
			Tools:              []responses.ToolUnionParam{weatherTool},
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
						Output: responses.ResponseInputItemFunctionCallOutputOutputUnionParam{OfString: openai.String(getWeather(call.Arguments))},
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
