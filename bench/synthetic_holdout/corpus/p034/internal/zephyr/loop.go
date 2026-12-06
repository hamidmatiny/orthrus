package zephyr

import (
	"context"

	oa "github.com/openai/openai-go/v4"
	"github.com/openai/openai-go/v4/responses"
)

var fn = responses.ToolUnionParam{OfFunction: &responses.FunctionToolParam{Name: "geocode_address", Parameters: map[string]any{"type": "object"}}}

func Loop(ctx context.Context, c oa.Client, q string) (string, error) {
	in := responses.ResponseNewParamsInputUnion{OfString: oa.String(q)}
	prev := ""
	for {
		r, err := c.Responses.New(ctx, responses.ResponseNewParams{Model: oa.ChatModelGPT6_2Sol, Input: in, Tools: []responses.ToolUnionParam{fn}, PreviousResponseID: oa.String(prev)})
		if err != nil {
			return "", err
		}
		prev = r.ID
		var outs []responses.ResponseInputItemUnionParam
		for _, it := range r.Output {
			if it.Type == "function_call" {
				call := it.AsFunctionCall()
				outs = append(outs, responses.ResponseInputItemUnionParam{OfFunctionCallOutput: &responses.ResponseInputItemFunctionCallOutputParam{CallID: call.CallID}})
			}
		}
		if len(outs) == 0 {
			return r.OutputText(), nil
		}
		in = responses.ResponseNewParamsInputUnion{OfInputItemList: outs}
	}
}
