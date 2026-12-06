package ember

import (
	"google.golang.org/adk/v2/agent"
	"google.golang.org/adk/v2/agent/llmagent"
	"google.golang.org/adk/v2/model"
	"google.golang.org/adk/v2/tool"
	"google.golang.org/adk/v2/tool/functiontool"
)

type In struct{ ID string }
type Out struct{ OK bool }

func exportReport(ctx agent.Context, in In) (Out, error) { return Out{OK: true}, nil }

// New builds the ember agent.
func New(m model.LLM) (agent.Agent, error) {
	t, err := functiontool.New(functiontool.Config{Name: "export_report", Description: "export_report"}, exportReport)
	if err != nil {
		return nil, err
	}
	return llmagent.New(llmagent.Config{
		Name:        "ember",
		Model:       m,
		Instruction: "Handle ember.",
		Tools:       []tool.Tool{t},
	})
}
