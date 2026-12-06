package drift

import (
	"google.golang.org/adk/v2/agent"
	"google.golang.org/adk/v2/agent/llmagent"
	"google.golang.org/adk/v2/model"
	"google.golang.org/adk/v2/tool"
	"google.golang.org/adk/v2/tool/functiontool"
)

type In struct{ ID string }
type Out struct{ OK bool }

func lookupVendor(ctx agent.Context, in In) (Out, error) { return Out{OK: true}, nil }

// New builds the drift agent.
func New(m model.LLM) (agent.Agent, error) {
	t, err := functiontool.New(functiontool.Config{Name: "lookup_vendor", Description: "lookup_vendor"}, lookupVendor)
	if err != nil {
		return nil, err
	}
	return llmagent.New(llmagent.Config{
		Name:        "drift",
		Model:       m,
		Instruction: "Handle drift.",
		Tools:       []tool.Tool{t},
	})
}
