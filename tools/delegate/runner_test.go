package main

import (
	"bytes"
	"context"
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

func writeFakeCLI(t *testing.T, binDir, name, scriptBody string) {
	t.Helper()
	p := filepath.Join(binDir, name)
	content := "#!/bin/sh\n" + scriptBody + "\n"
	if err := os.WriteFile(p, []byte(content), 0o755); err != nil {
		t.Fatalf("write fake CLI %s: %v", name, err)
	}
}

func setupDelegationConfig(t *testing.T, home, orchestrator, cfgJSON string) {
	t.Helper()
	dir, err := StoreDir(home, orchestrator)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(dir, 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "delegation.json"), []byte(cfgJSON), 0o600); err != nil {
		t.Fatal(err)
	}
}

func initTempGitRepo(t *testing.T) string {
	t.Helper()
	dir := t.TempDir()
	cmds := [][]string{
		{"git", "-C", dir, "init", "-b", "main"},
		{"git", "-C", dir, "config", "user.email", "test@example.com"},
		{"git", "-C", dir, "config", "user.name", "Test User"},
	}
	for _, c := range cmds {
		if out, err := exec.Command(c[0], c[1:]...).CombinedOutput(); err != nil {
			t.Fatalf("git setup %v failed: %v (%s)", c, err, string(out))
		}
	}
	if err := os.WriteFile(filepath.Join(dir, "README.md"), []byte("hello\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	for _, c := range [][]string{
		{"git", "-C", dir, "add", "README.md"},
		{"git", "-C", dir, "commit", "-m", "initial"},
	} {
		if out, err := exec.Command(c[0], c[1:]...).CombinedOutput(); err != nil {
			t.Fatalf("git commit %v failed: %v (%s)", c, err, string(out))
		}
	}
	return dir
}

func TestBuildCommandAllHarnesses(t *testing.T) {
	ctx := context.Background()

	tests := []struct {
		name     string
		cand     Candidate
		role     string
		wantArgs []string
	}{
		{
			name: "agy reviewer default plan",
			cand: Candidate{Harness: "agy", Model: "carbon"},
			role: "reviewer",
			wantArgs: []string{
				"agy", "-p",
				"Read /tmp/h.md and execute the task. Summarize files changed, verification results, and any blockers.",
				"--model", "carbon", "--mode", "plan", "--output-format", "json", "--print-timeout", "120s",
			},
		},
		{
			name: "codex implementer default workspace-write",
			cand: Candidate{Harness: "codex", Model: "terra"},
			role: "implementer",
			wantArgs: []string{
				"codex", "exec", "--model", "terra", "--json", "--sandbox", "workspace-write",
				"Read /tmp/h.md and execute the task. Report changed files, verification results, and blockers.",
			},
		},
		{
			name: "claude implementer default acceptEdits",
			cand: Candidate{Harness: "claude", Model: "sonnet"},
			role: "implementer",
			wantArgs: []string{
				"claude", "-p",
				"Read /tmp/h.md and execute the task. Summarize files changed, verification results, and any blockers.",
				"--model", "sonnet", "--permission-mode", "acceptEdits", "--output-format", "json",
			},
		},
		{
			name: "omp implementer",
			cand: Candidate{Harness: "omp", Model: "glm53-flash"},
			role: "implementer",
			wantArgs: []string{
				"omp", "-p", "--model=glm53-flash", "--mode=json", "--cwd=/repo", "--no-session",
				"Read /tmp/h.md and execute the task. Summarize files changed, verification results, and any blockers.",
			},
		},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			cmd, err := BuildCommand(ctx, tc.cand, tc.role, "/tmp/h.md", "/repo", 120)
			if err != nil {
				t.Fatal(err)
			}
			if len(cmd.Args) != len(tc.wantArgs) {
				t.Fatalf("args len = %d (%v), want %d (%v)", len(cmd.Args), cmd.Args, len(tc.wantArgs), tc.wantArgs)
			}
			for i := range tc.wantArgs {
				if cmd.Args[i] != tc.wantArgs[i] {
					t.Fatalf("arg[%d] = %q, want %q", i, cmd.Args[i], tc.wantArgs[i])
				}
			}
			if cmd.Dir != "/repo" {
				t.Fatalf("cmd.Dir = %q, want /repo", cmd.Dir)
			}
		})
	}
}

func TestRunnerSuccessAndFailover(t *testing.T) {
	home := t.TempDir()
	binDir := t.TempDir()
	workDir := t.TempDir()
	handoff := filepath.Join(t.TempDir(), "handoff.md")
	if err := os.WriteFile(handoff, []byte("# Task\n"), 0o644); err != nil {
		t.Fatal(err)
	}

	// Fake codex fails with 429; fake omp succeeds.
	writeFakeCLI(t, binDir, "codex", `echo "HTTP 429 rate limited" >&2; exit 1`)
	writeFakeCLI(t, binDir, "omp", `echo '{"status":"ok","summary":"done"}'; exit 0`)

	t.Setenv("PATH", binDir+string(os.PathListSeparator)+os.Getenv("PATH"))

	setupDelegationConfig(t, home, "agy", `{
		"circuit_breaker": {"failure_threshold": 1, "cooldown_seconds": 300, "probe_timeout_seconds": 5},
		"roles": {
			"implementer": [
				{"harness": "codex", "model": "terra"},
				{"harness": "omp", "model": "glm53-flash"}
			]
		}
	}`)

	res, err := Run(context.Background(), RunOptions{
		Orchestrator: "agy",
		Role:         "implementer",
		Handoff:      handoff,
		Task:         "implement feature",
		Cwd:          workDir,
		Home:         home,
		TimeoutSec:   30,
		MaxFailovers: 2,
		Env:          EnvironMap(),
	})
	if err != nil {
		t.Fatalf("Run error: %v", err)
	}
	if res.Status != "success" {
		t.Fatalf("status = %q, want success (res=%+v)", res.Status, res)
	}
	if len(res.Attempts) != 2 {
		t.Fatalf("attempts = %d, want 2", len(res.Attempts))
	}
	if res.Attempts[0].TargetID != "codex:terra" || res.Attempts[0].Status != "failed" {
		t.Fatalf("attempt 0 unexpected: %+v", res.Attempts[0])
	}
	if res.Attempts[1].TargetID != "omp:glm53-flash" || res.Attempts[1].Status != "success" {
		t.Fatalf("attempt 1 unexpected: %+v", res.Attempts[1])
	}

	// Verify output file and status file exist and are valid.
	if _, err := os.Stat(res.OutputFile); err != nil {
		t.Fatalf("output file missing: %v", err)
	}
	statusBytes, err := os.ReadFile(res.StatusFile)
	if err != nil {
		t.Fatalf("status file missing: %v", err)
	}
	var st HandoffStatus
	if err := json.Unmarshal(statusBytes, &st); err != nil {
		t.Fatalf("invalid status json: %v", err)
	}
	if st.Status != "success" || st.Target != "omp:glm53-flash" {
		t.Fatalf("unexpected status file content: %+v", st)
	}

	// Verify circuit breaker recorded codex:terra as open and omp:glm53-flash as closed.
	cb, err := LoadCircuitStore(home, "agy")
	if err != nil {
		t.Fatal(err)
	}
	if cb.Targets["codex:terra"].State != StateOpen {
		t.Fatalf("expected codex:terra open, got %+v", cb.Targets["codex:terra"])
	}
	if cb.Targets["omp:glm53-flash"].State != StateClosed {
		t.Fatalf("expected omp:glm53-flash closed, got %+v", cb.Targets["omp:glm53-flash"])
	}
}

func TestRunnerBlockedDoesNotFailoverOrTripCircuit(t *testing.T) {
	home := t.TempDir()
	binDir := t.TempDir()
	workDir := t.TempDir()
	handoff := filepath.Join(t.TempDir(), "handoff.md")
	if err := os.WriteFile(handoff, []byte("# Task\n"), 0o644); err != nil {
		t.Fatal(err)
	}

	writeFakeCLI(t, binDir, "agy", `echo '{"result":"BLOCKED: branch mismatch expected feat/x got main"}'; exit 0`)
	writeFakeCLI(t, binDir, "claude", `echo "should not be called"; exit 0`)

	t.Setenv("PATH", binDir+string(os.PathListSeparator)+os.Getenv("PATH"))

	setupDelegationConfig(t, home, "codex", `{
		"roles": {
			"reviewer": [
				{"harness": "agy", "model": "carbon"},
				{"harness": "claude", "model": "sonnet"}
			]
		}
	}`)

	res, err := Run(context.Background(), RunOptions{
		Orchestrator: "codex",
		Role:         "reviewer",
		Handoff:      handoff,
		Cwd:          workDir,
		Home:         home,
		TimeoutSec:   30,
		MaxFailovers: 2,
		Env:          EnvironMap(),
	})
	if err != nil {
		t.Fatalf("Run error: %v", err)
	}
	if res.Status != "blocked" {
		t.Fatalf("status = %q, want blocked", res.Status)
	}
	if len(res.Attempts) != 1 {
		t.Fatalf("expected 1 attempt (no failover on BLOCKED), got %d", len(res.Attempts))
	}

	// Circuit breaker must remain untouched.
	cb, err := LoadCircuitStore(home, "codex")
	if err != nil {
		t.Fatal(err)
	}
	if len(cb.Targets) != 0 {
		t.Fatalf("expected circuit breaker untouched on BLOCKED, got %+v", cb.Targets)
	}
}

func TestRunnerDirtyWorkspaceRefusesFailover(t *testing.T) {
	home := t.TempDir()
	binDir := t.TempDir()
	repoDir := initTempGitRepo(t)
	handoff := filepath.Join(t.TempDir(), "handoff.md")
	if err := os.WriteFile(handoff, []byte("# Task\n"), 0o644); err != nil {
		t.Fatal(err)
	}

	// Candidate 1 modifies a tracked file and then fails.
	writeFakeCLI(t, binDir, "codex", `echo "partial edit" >> README.md; echo "crash" >&2; exit 1`)
	writeFakeCLI(t, binDir, "omp", `echo "should not run"; exit 0`)

	t.Setenv("PATH", binDir+string(os.PathListSeparator)+os.Getenv("PATH"))

	setupDelegationConfig(t, home, "agy", `{
		"roles": {
			"implementer": [
				{"harness": "codex", "model": "terra"},
				{"harness": "omp", "model": "glm53-flash"}
			]
		}
	}`)

	res, err := Run(context.Background(), RunOptions{
		Orchestrator: "agy",
		Role:         "implementer",
		Handoff:      handoff,
		Cwd:          repoDir,
		Home:         home,
		TimeoutSec:   30,
		MaxFailovers: 2,
		Env:          EnvironMap(),
	})
	if err != nil {
		t.Fatalf("Run error: %v", err)
	}
	if res.Status != "failed" || !res.DirtyWorkspace {
		t.Fatalf("expected failed with dirty_workspace=true, got %+v", res)
	}
	if len(res.Attempts) != 1 {
		t.Fatalf("expected 1 attempt (refused failover on dirty workspace), got %d", len(res.Attempts))
	}

	statusBytes, err := os.ReadFile(res.StatusFile)
	if err != nil {
		t.Fatal(err)
	}
	var st HandoffStatus
	if err := json.Unmarshal(statusBytes, &st); err != nil {
		t.Fatal(err)
	}
	if !st.DirtyWorkspace || st.Status != "failed" {
		t.Fatalf("unexpected status file: %+v", st)
	}
}

func TestCLIExitCodes(t *testing.T) {
	home := t.TempDir()
	binDir := t.TempDir()
	handoff := filepath.Join(t.TempDir(), "h.md")
	_ = os.WriteFile(handoff, []byte("# Task\n"), 0o644)

	// 1. Unconfigured route -> exit 0, status unconfigured.
	var out, errBuf bytes.Buffer
	code := runCLI([]string{"route", "--orchestrator", "agy", "--role", "implementer", "--home", home}, &out, &errBuf)
	if code != 0 || !strings.Contains(out.String(), `"unconfigured"`) {
		t.Fatalf("unconfigured route: code=%d out=%s err=%s", code, out.String(), errBuf.String())
	}

	// 2. Configured but missing binary -> exit 2, status unavailable.
	setupDelegationConfig(t, home, "agy", `{"roles":{"implementer":[{"harness":"codex","model":"terra"}]}}`)
	t.Setenv("PATH", binDir)
	out.Reset()
	errBuf.Reset()
	code = runCLI([]string{"route", "--orchestrator", "agy", "--role", "implementer", "--home", home}, &out, &errBuf)
	if code != 2 || !strings.Contains(out.String(), `"unavailable"`) {
		t.Fatalf("unavailable route: code=%d out=%s err=%s", code, out.String(), errBuf.String())
	}

	// 3. BLOCKED run -> exit 3.
	writeFakeCLI(t, binDir, "codex", `echo "BLOCKED: wrong HEAD"; exit 0`)
	out.Reset()
	errBuf.Reset()
	code = runCLI([]string{"run", "--orchestrator", "agy", "--role", "implementer", "--handoff", handoff, "--cwd", t.TempDir(), "--home", home}, &out, &errBuf)
	if code != 3 || !strings.Contains(out.String(), `"blocked"`) {
		t.Fatalf("blocked run: code=%d out=%s err=%s", code, out.String(), errBuf.String())
	}

	// 4. status & reset -> exit 0.
	out.Reset()
	errBuf.Reset()
	code = runCLI([]string{"status", "--orchestrator", "agy", "--home", home}, &out, &errBuf)
	if code != 0 || !strings.Contains(out.String(), `"codex:terra"`) {
		t.Fatalf("status: code=%d out=%s err=%s", code, out.String(), errBuf.String())
	}

	out.Reset()
	errBuf.Reset()
	code = runCLI([]string{"reset", "--orchestrator", "agy", "--home", home}, &out, &errBuf)
	if code != 0 || !strings.Contains(out.String(), `"reset"`) {
		t.Fatalf("reset: code=%d out=%s err=%s", code, out.String(), errBuf.String())
	}
}
