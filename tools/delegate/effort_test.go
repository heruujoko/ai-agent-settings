package main

import (
	"context"
	"strings"
	"testing"
)

func TestCodexReasoningEffort(t *testing.T) {
	for _, effort := range []string{"low", "medium", "high", "xhigh", "max", "ultra"} {
		c := Candidate{Harness: "codex", Model: "gpt-6.2-sol", ReasoningEffort: effort}
		if err := ValidateCandidate(c); err != nil {
			t.Fatalf("%s: %v", effort, err)
		}
		cmd, err := BuildCommand(context.Background(), c, "reviewer", "/tmp/h.md", "/tmp", 1)
		if err != nil {
			t.Fatal(err)
		}
		want := "model_reasoning_effort=" + effort
		if !strings.Contains(strings.Join(cmd.Args, "\x00"), "-c\x00"+want) {
			t.Fatalf("missing effort override in %v", cmd.Args)
		}
	}
}

func TestReasoningEffortRejectsUnsupportedValuesAndHarnesses(t *testing.T) {
	for _, c := range []Candidate{
		{Harness: "codex", Model: "x", ReasoningEffort: "invalid"},
		{Harness: "agy", Model: "gemini-4-hydrogen-medium", ReasoningEffort: "medium"},
		{Harness: "omp", Model: "x", ReasoningEffort: "high"},
	} {
		if err := ValidateCandidate(c); err == nil {
			t.Fatalf("accepted unsupported candidate %+v", c)
		}
	}
}
