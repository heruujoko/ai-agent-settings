package main

import (
	"bytes"
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"sync"
	"testing"
)

func TestNativeLifecycleReservesHandoffAndStopsReplay(t *testing.T) {
	home, cwd := t.TempDir(), initTempGitRepo(t)
	bin := t.TempDir()
	writeFakeCLI(t, bin, "codex", "exit 0")
	t.Setenv("PATH", bin+string(os.PathListSeparator)+os.Getenv("PATH"))
	setupDelegationConfig(t, home, "codex", `{"roles":{"implementer":[{"harness":"codex","model":"test"}]}}`)
	c := Candidate{Harness: "codex", Model: "test"}
	selection := filepath.Join(t.TempDir(), "selection.json")
	data, _ := json.Marshal(RouteOutput{Status: "ok", Orchestrator: "codex", Role: "implementer", TargetID: c.TargetID(), Selected: &c})
	if err := os.WriteFile(selection, data, 0600); err != nil {
		t.Fatal(err)
	}
	handoff := filepath.Join(t.TempDir(), "handoff")
	args := []string{"--orchestrator", "codex", "--role", "implementer", "--selection", selection, "--cwd", cwd, "--home", home, "--handoff", handoff}
	var out, stderr bytes.Buffer
	if code := cmdNativeBegin(args, &out, &stderr); code != 0 {
		t.Fatalf("begin: %s", stderr.String())
	}
	if code := cmdNativeBegin(args, &out, &stderr); code == 0 {
		t.Fatal("duplicate begin succeeded")
	}
	if err := os.WriteFile(filepath.Join(cwd, "new-file"), []byte("change"), 0600); err != nil {
		t.Fatal(err)
	}
	if code := cmdNativeFinish([]string{"--handoff", handoff, "--outcome", "failed", "--diagnostic", "timeout"}, &out, &stderr); code != 0 {
		t.Fatalf("finish: %s", stderr.String())
	}
	stateBytes, err := os.ReadFile(nativePath(handoff))
	if err != nil {
		t.Fatal(err)
	}
	var state nativeAttempt
	if err := json.Unmarshal(stateBytes, &state); err != nil {
		t.Fatal(err)
	}
	if state.Status != "failed" || !state.DirtyWorkspace {
		t.Fatalf("bad state: %+v", state)
	}
	if code := cmdNativeFinish([]string{"--handoff", handoff, "--outcome", "failed"}, &out, &stderr); code == 0 {
		t.Fatal("duplicate finish succeeded")
	}
	_, err = Run(context.Background(), RunOptions{Orchestrator: "codex", Role: "implementer", Handoff: handoff, Home: home, Cwd: cwd})
	if err == nil {
		t.Fatal("runner replay succeeded")
	}
}

func TestNativeDigestIncludesSiblingOutsideWorkingDirectory(t *testing.T) {
	root := initTempGitRepo(t)
	sub := filepath.Join(root, "module")
	if err := os.Mkdir(sub, 0700); err != nil {
		t.Fatal(err)
	}
	sibling := filepath.Join(root, "README.md")
	if err := os.WriteFile(sibling, []byte("preexisting dirty"), 0600); err != nil {
		t.Fatal(err)
	}
	before, err := nativeWorkspaceDigest(sub)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(sibling, []byte("other dirty content"), 0600); err != nil {
		t.Fatal(err)
	}
	after, err := nativeWorkspaceDigest(sub)
	if err != nil {
		t.Fatal(err)
	}
	if before == after {
		t.Fatal("digest missed modified sibling")
	}
}

func TestNativeAndSubprocessCannotStartSameHandoff(t *testing.T) {
	home, cwd := t.TempDir(), initTempGitRepo(t)
	bin := t.TempDir()
	writeFakeCLI(t, bin, "codex", "sleep 1; exit 0")
	t.Setenv("PATH", bin+string(os.PathListSeparator)+os.Getenv("PATH"))
	setupDelegationConfig(t, home, "codex", `{"roles":{"implementer":[{"harness":"codex","model":"one"}]}}`)
	c := Candidate{Harness: "codex", Model: "one"}
	selection := filepath.Join(t.TempDir(), "selection.json")
	data, _ := json.Marshal(RouteOutput{Status: "ok", Orchestrator: "codex", Role: "implementer", TargetID: c.TargetID(), Selected: &c})
	if err := os.WriteFile(selection, data, 0600); err != nil {
		t.Fatal(err)
	}
	handoff := filepath.Join(t.TempDir(), "handoff")
	if err := os.WriteFile(handoff, []byte("task"), 0600); err != nil {
		t.Fatal(err)
	}
	start := make(chan struct{})
	var wg sync.WaitGroup
	wg.Add(2)
	var nativeOK, runOK bool
	go func() {
		defer wg.Done()
		<-start
		var out, stderr bytes.Buffer
		nativeOK = cmdNativeBegin([]string{"--orchestrator", "codex", "--role", "implementer", "--selection", selection, "--cwd", cwd, "--home", home, "--handoff", handoff}, &out, &stderr) == 0
	}()
	go func() {
		defer wg.Done()
		<-start
		res, err := Run(context.Background(), RunOptions{Orchestrator: "codex", Role: "implementer", Handoff: handoff, Selection: selection, Home: home, Cwd: cwd, Env: testEnv()})
		runOK = err == nil && res.Status == "success"
	}()
	close(start)
	wg.Wait()
	if nativeOK == runOK {
		t.Fatalf("expected exactly one execution; native=%v runner=%v", nativeOK, runOK)
	}
}

func TestNativeFailureCircuitUsesKnownDiagnosticAndUnknownCannotResume(t *testing.T) {
	for _, diagnostic := range []string{"", "auth"} {
		t.Run("diagnostic="+diagnostic, func(t *testing.T) {
			home, cwd := t.TempDir(), initTempGitRepo(t)
			bin := t.TempDir()
			writeFakeCLI(t, bin, "codex", "exit 0")
			t.Setenv("PATH", bin+string(os.PathListSeparator)+os.Getenv("PATH"))
			setupDelegationConfig(t, home, "codex", `{"circuit_breaker":{"failure_threshold":2},"roles":{"implementer":[{"harness":"codex","model":"one"}]}}`)
			c := Candidate{Harness: "codex", Model: "one"}
			selection := filepath.Join(t.TempDir(), "selection")
			data, _ := json.Marshal(RouteOutput{Status: "ok", Orchestrator: "codex", Role: "implementer", TargetID: c.TargetID(), Selected: &c})
			if err := os.WriteFile(selection, data, 0600); err != nil {
				t.Fatal(err)
			}
			handoff := filepath.Join(t.TempDir(), "handoff")
			var out, stderr bytes.Buffer
			if cmdNativeBegin([]string{"--orchestrator", "codex", "--role", "implementer", "--selection", selection, "--cwd", cwd, "--home", home, "--handoff", handoff}, &out, &stderr) != 0 {
				t.Fatal(stderr.String())
			}
			args := []string{"--handoff", handoff, "--outcome", "failed"}
			if diagnostic != "" {
				args = append(args, "--diagnostic", diagnostic)
			}
			if cmdNativeFinish(args, &out, &stderr) != 0 {
				t.Fatal(stderr.String())
			}
			store, err := LoadCircuitStore(home, "codex")
			if err != nil {
				t.Fatal(err)
			}
			s := store.Targets[c.TargetID()]
			if s == nil || s.ConsecutiveFailures != 1 {
				t.Fatalf("bad circuit %+v", s)
			}
			if diagnostic == "auth" && (s.State != StateOpen || s.LastErrorSignature != "deterministic:auth") {
				t.Fatalf("bad auth classification %+v", s)
			}
			if diagnostic == "" {
				if s.LastErrorSignature != "" {
					t.Fatalf("invented signature %+v", s)
				}
				if _, err := consumeNativeContinuation(handoff, "codex", "implementer", cwd, home); err == nil {
					t.Fatal("unknown diagnostic resumed")
				}
			}
		})
	}
}

func TestNativeBeginRejectsDifferentHarnessAndChangedConfig(t *testing.T) {
	home, cwd := t.TempDir(), initTempGitRepo(t)
	bin := t.TempDir()
	writeFakeCLI(t, bin, "codex", "exit 0")
	t.Setenv("PATH", bin+string(os.PathListSeparator)+os.Getenv("PATH"))
	setupDelegationConfig(t, home, "codex", `{"roles":{"implementer":[{"harness":"codex","model":"new"}]}}`)
	for _, candidate := range []Candidate{{Harness: "agy", Model: "x"}, {Harness: "codex", Model: "old"}} {
		selection := filepath.Join(t.TempDir(), "selection.json")
		data, _ := json.Marshal(RouteOutput{Status: "ok", Orchestrator: "codex", Role: "implementer", TargetID: candidate.TargetID(), Selected: &candidate})
		_ = os.WriteFile(selection, data, 0600)
		var out, stderr bytes.Buffer
		code := cmdNativeBegin([]string{"--orchestrator", "codex", "--role", "implementer", "--selection", selection, "--cwd", cwd, "--home", home, "--handoff", filepath.Join(t.TempDir(), "handoff")}, &out, &stderr)
		if code == 0 {
			t.Fatalf("accepted %v", candidate)
		}
	}
}

func TestNativeFailureContinuesToUntriedCandidateOnlyWhenContentUnchanged(t *testing.T) {
	for _, tc := range []struct {
		name, outcome string
		mutate        bool
		mutateAfter   bool
		wantRun       bool
	}{{"clean with preexisting edits", "failed", false, false, true}, {"changed existing dirty file", "failed", true, false, false}, {"changed after finish", "failed", false, true, false}, {"blocked", "blocked", false, false, false}} {
		t.Run(tc.name, func(t *testing.T) {
			home, cwd := t.TempDir(), initTempGitRepo(t)
			bin := t.TempDir()
			writeFakeCLI(t, bin, "codex", "exit 0")
			writeFakeCLI(t, bin, "omp", `echo 'fallback executed'; exit 0`)
			t.Setenv("PATH", bin+string(os.PathListSeparator)+os.Getenv("PATH"))
			setupDelegationConfig(t, home, "codex", `{"roles":{"implementer":[{"harness":"codex","model":"one"},{"harness":"omp","model":"two"}]}}`)
			file := filepath.Join(cwd, "README.md")
			if err := os.WriteFile(file, []byte("preexisting dirty"), 0600); err != nil {
				t.Fatal(err)
			}
			c := Candidate{Harness: "codex", Model: "one"}
			selection := filepath.Join(t.TempDir(), "selection.json")
			data, _ := json.Marshal(RouteOutput{Status: "ok", Orchestrator: "codex", Role: "implementer", TargetID: c.TargetID(), Selected: &c})
			if err := os.WriteFile(selection, data, 0600); err != nil {
				t.Fatal(err)
			}
			handoff := filepath.Join(t.TempDir(), "handoff.md")
			if err := os.WriteFile(handoff, []byte("task"), 0600); err != nil {
				t.Fatal(err)
			}
			var out, stderr bytes.Buffer
			if cmdNativeBegin([]string{"--orchestrator", "codex", "--role", "implementer", "--selection", selection, "--cwd", cwd, "--home", home, "--handoff", handoff}, &out, &stderr) != 0 {
				t.Fatal(stderr.String())
			}
			if tc.mutate {
				if err := os.WriteFile(file, []byte("different content"), 0600); err != nil {
					t.Fatal(err)
				}
			}
			finishArgs := []string{"--handoff", handoff, "--outcome", tc.outcome}
			if tc.outcome == "failed" {
				finishArgs = append(finishArgs, "--diagnostic", "timeout")
			}
			if cmdNativeFinish(finishArgs, &out, &stderr) != 0 {
				t.Fatal(stderr.String())
			}
			if tc.mutateAfter {
				if err := os.WriteFile(file, []byte("changed after finish"), 0600); err != nil {
					t.Fatal(err)
				}
			}
			opts := RunOptions{Orchestrator: "codex", Role: "implementer", Handoff: handoff, Home: home, Cwd: cwd, ResumeNative: true, MaxFailovers: 2, Env: testEnv()}
			res, err := Run(context.Background(), opts)
			if tc.wantRun {
				if err != nil || res.Status != "success" || res.Selected == nil || res.Selected.Harness != "omp" {
					t.Fatalf("continuation %+v err %v", res, err)
				}
				if _, err := Run(context.Background(), opts); err == nil {
					t.Fatal("replay succeeded")
				}
			} else if err == nil {
				t.Fatalf("unsafe continuation: %+v", res)
			}
		})
	}
}
