package vertex

import (
	"testing"

	"google.golang.org/adk/v2/agent/llmagent"
)

func TestBuild(t *testing.T) {
	if _, err := llmagent.New(llmagent.Config{Name: "vertex-test"}); err != nil {
		t.Fatal(err)
	}
}
