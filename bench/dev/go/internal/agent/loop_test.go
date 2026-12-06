package agent

import (
	"testing"

	"google.golang.org/adk/v2/agent/llmagent"
)

func TestAgentConfig(t *testing.T) {
	a, err := llmagent.New(llmagent.Config{Name: "test-agent", Instruction: "test", Tools: nil})
	if err != nil || a == nil {
		t.Fatal(err)
	}
}
