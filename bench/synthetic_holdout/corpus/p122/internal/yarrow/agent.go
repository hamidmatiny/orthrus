package yarrow

import (
	"google.golang.org/adk/v2/agent"
	"google.golang.org/adk/v2/agent/llmagent"
	"google.golang.org/adk/v2/model"
	"google.golang.org/adk/v2/tool"
	"google.golang.org/adk/v2/tool/functiontool"
)

type In struct{ ID string }
type Out struct{ OK bool }

func reserveSlot(ctx agent.Context, in In) (Out, error) { return Out{OK: true}, nil }

// New builds the yarrow agent.
func New(m model.LLM) (agent.Agent, error) {
	t, err := functiontool.New(functiontool.Config{Name: "reserve_slot", Description: "reserve_slot"}, reserveSlot)
	if err != nil {
		return nil, err
	}
	return llmagent.New(llmagent.Config{
		Name:        "yarrow",
		Model:       m,
		Instruction: "Handle yarrow.",
		Tools:       []tool.Tool{t},
	})
}
