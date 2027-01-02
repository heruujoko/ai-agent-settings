package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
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

// testEnv returns an env map with jev provider settings stripped so multi-candidate
// Run tests select deterministically via fallback instead of calling a live jev
// endpoint inherited from the ambient environment.
func testEnv() map[string]string {
	env := EnvironMap()
	for _, k := range []string{
		"AGENT_STACK_PROVIDER", "AGENT_STACK_ENDPOINT", "AGENT_STACK_API_URL",
		"AGENT_STACK_JEV_URL", "AGENT_STACK_API_KEY", "JEV_API_KEY",
		"CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN",
	} {
		delete(env, k)
	}
	return env
}

func TestRunnerDelegationEnvironment(t *testing.T) {
	for _, harness := range []string{"agy", "codex", "claude", "omp"} {
		for _, role := range []string{"verifier", "implementer"} {
			t.Run(harness+"/"+role, func(t *testing.T) {
				home, bin, cwd := t.TempDir(), t.TempDir(), t.TempDir()
				t.Setenv("PATH", bin+string(os.PathListSeparator)+os.Getenv("PATH"))
				writeFakeCLI(t, bin, harness, `printf '%s|%s|%s' "$AGENT_STACK_DELEGATE_ORCHESTRATOR" "$AGENT_STACK_DELEGATE_ROLE" "$AGENT_STACK_DELEGATE_TARGET"`)
				setupDelegationConfig(t, home, "agy", `{"roles":{"`+role+`":[{"harness":"`+harness+`","model":"test-model"}]}}`)
				env := testEnv()
				env["AGENT_STACK_DELEGATE_ROLE"] = "verifier"
				env["AGENT_STACK_DELEGATE_ORCHESTRATOR"] = "stale"
				env["AGENT_STACK_DELEGATE_TARGET"] = "stale"
				res, err := Run(context.Background(), RunOptions{Orchestrator: "agy", Role: role, Handoff: filepath.Join(t.TempDir(), "handoff"), Cwd: cwd, Home: home, Env: env})
				if err != nil || res.Status != "success" {
					t.Fatalf("Run: %+v %v", res, err)
				}
				out, err := os.ReadFile(res.OutputFile)
				if err != nil || string(out) != "agy|"+role+"|"+harness+":test-model" {
					t.Fatalf("environment = %q, %v", out, err)
				}
			})
		}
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
			name: "agy planner default plan",
			cand: Candidate{Harness: "agy", Model: "carbon"},
			role: "planner",
			wantArgs: []string{
				"agy", "-p",
				"Read /tmp/h.md and execute the task. Summarize files changed, verification results, and any blockers.",
				"--model", "carbon", "--mode", "plan", "--output-format", "json", "--print-timeout", "120s",
			},
		},
		{
			name: "codex planner unsandboxed",
			cand: Candidate{Harness: "codex", Model: "terra"},
			role: "planner",
			wantArgs: []string{
				"codex", "exec", "--model", "terra", "--json", "--dangerously-bypass-approvals-and-sandbox",
				"Read /tmp/h.md and execute the task. Report changed files, verification results, and blockers.",
			},
		},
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
			name: "codex implementer unsandboxed",
			cand: Candidate{Harness: "codex", Model: "terra"},
			role: "implementer",
			wantArgs: []string{
				"codex", "exec", "--model", "terra", "--json", "--dangerously-bypass-approvals-and-sandbox",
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

func TestBuildCommandAgySkipPermissions(t *testing.T) {
	ctx := context.Background()

	baseWant := []string{
		"agy", "-p",
		"Read /tmp/h.md and execute the task. Summarize files changed, verification results, and any blockers.",
		"--model", "neon", "--mode", "plan", "--output-format", "json", "--print-timeout", "120s",
	}

	tests := []struct {
		name     string
		cand     Candidate
		wantFlag bool
	}{
		{name: "skip_permissions true appends flag", cand: Candidate{Harness: "agy", Model: "neon", Mode: "plan", SkipPermissions: true}, wantFlag: true},
		{name: "skip_permissions false omits flag", cand: Candidate{Harness: "agy", Model: "neon", Mode: "plan", SkipPermissions: false}, wantFlag: false},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			cmd, err := BuildCommand(ctx, tc.cand, "planner", "/tmp/h.md", "/repo", 120)
			if err != nil {
				t.Fatal(err)
			}
			wantLen := len(baseWant)
			if tc.wantFlag {
				wantLen++
			}
			if len(cmd.Args) != wantLen {
				t.Fatalf("args len = %d (%v), want %d (%v)", len(cmd.Args), cmd.Args, wantLen, baseWant)
			}
			for i, want := range baseWant {
				if cmd.Args[i] != want {
					t.Fatalf("arg[%d] = %q, want %q", i, cmd.Args[i], want)
				}
			}
			if tc.wantFlag {
				if last := cmd.Args[len(cmd.Args)-1]; last != "--dangerously-skip-permissions" {
					t.Fatalf("last arg = %q, want --dangerously-skip-permissions", last)
				}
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
		Env:          testEnv(),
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

func TestRunnerUsesRouteSelectionFirstAndStillFailsOver(t *testing.T) {
	home, binDir, workDir := t.TempDir(), t.TempDir(), t.TempDir()
	handoff := filepath.Join(t.TempDir(), "handoff.md")
	if err := os.WriteFile(handoff, []byte("task"), 0600); err != nil {
		t.Fatal(err)
	}
	writeFakeCLI(t, binDir, "codex", `echo 'success'; exit 0`)
	writeFakeCLI(t, binDir, "omp", `echo 'error' >&2; exit 1`)
	t.Setenv("PATH", binDir+string(os.PathListSeparator)+os.Getenv("PATH"))
	setupDelegationConfig(t, home, "agy", `{"roles":{"implementer":[{"harness":"codex","model":"terra"},{"harness":"omp","model":"flash"}]}}`)
	selected := Candidate{Harness: "omp", Model: "flash"}
	route := RouteOutput{Status: "ok", Orchestrator: "agy", Role: "implementer", TargetID: selected.TargetID(), Selected: &selected}
	data, _ := json.Marshal(route)
	selection := filepath.Join(t.TempDir(), "route.json")
	if err := os.WriteFile(selection, data, 0600); err != nil {
		t.Fatal(err)
	}
	res, err := Run(context.Background(), RunOptions{Orchestrator: "agy", Role: "implementer", Handoff: handoff, Selection: selection, Cwd: workDir, Home: home, TimeoutSec: 30, MaxFailovers: 2, Env: testEnv()})
	if err != nil {
		t.Fatal(err)
	}
	if res.Status != "success" || len(res.Attempts) != 2 || res.Attempts[0].TargetID != "omp:flash" || res.Attempts[1].TargetID != "codex:terra" {
		t.Fatalf("unexpected attempts: %+v", res)
	}
	selected.Description = "changed after routing"
	route.Selected = &selected
	data, _ = json.Marshal(route)
	if err := os.WriteFile(selection, data, 0600); err != nil {
		t.Fatal(err)
	}
	res, err = Run(context.Background(), RunOptions{Orchestrator: "agy", Role: "implementer", Handoff: handoff, Selection: selection, Cwd: workDir, Home: home, Env: testEnv()})
	if err != nil || res.Status != "unavailable" {
		t.Fatalf("changed candidate accepted: %+v %v", res, err)
	}
	route.Role = "reviewer"
	data, _ = json.Marshal(route)
	if err := os.WriteFile(selection, data, 0600); err != nil {
		t.Fatal(err)
	}
	_, err = Run(context.Background(), RunOptions{Orchestrator: "agy", Role: "implementer", Handoff: handoff, Selection: selection, Cwd: workDir, Home: home, Env: testEnv()})
	if err == nil {
		t.Fatal("selection from a different role accepted")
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
		Env:          testEnv(),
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
		Env:          testEnv(),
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

func TestIsReadOnlyRolePlanner(t *testing.T) {
	for _, role := range []string{"planner", "Planner", " planner "} {
		if !isReadOnlyRole(role) {
			t.Fatalf("isReadOnlyRole(%q) = false, want true", role)
		}
	}
	if isReadOnlyRole("implementer") {
		t.Fatal("isReadOnlyRole(implementer) = true, want false")
	}
}

func TestRunnerPinnedTargetRunsOnlyThatCandidate(t *testing.T) {
	home := t.TempDir()
	binDir := t.TempDir()
	workDir := t.TempDir()
	handoff := filepath.Join(t.TempDir(), "handoff.md")
	if err := os.WriteFile(handoff, []byte("# Task\n"), 0o644); err != nil {
		t.Fatal(err)
	}

	// First candidate fails; pinning the second must succeed without touching the first.
	writeFakeCLI(t, binDir, "codex", `echo "should not run codex" >&2; exit 1`)
	writeFakeCLI(t, binDir, "omp", `echo '{"status":"ok"}'; exit 0`)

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
		Task:         "implement feature",
		Target:       " omp:glm53-flash ",
		Cwd:          workDir,
		Home:         home,
		TimeoutSec:   30,
		MaxFailovers: 2,
		Env:          testEnv(),
	})
	if err != nil {
		t.Fatalf("Run error: %v", err)
	}
	if res.Status != "success" {
		t.Fatalf("status = %q, want success (%+v)", res.Status, res)
	}
	if res.Source != "pinned" {
		t.Fatalf("source = %q, want pinned", res.Source)
	}
	if len(res.Attempts) != 1 || res.Attempts[0].TargetID != "omp:glm53-flash" || res.Attempts[0].Status != "success" {
		t.Fatalf("unexpected attempts: %+v", res.Attempts)
	}
	if res.Attempts[0].Source != "pinned" {
		t.Fatalf("attempt source = %q, want pinned", res.Attempts[0].Source)
	}

	// Failed, unpinned candidate's circuit breaker entry must stay untouched.
	cb, err := LoadCircuitStore(home, "agy")
	if err != nil {
		t.Fatal(err)
	}
	if _, tracked := cb.Targets["codex:terra"]; tracked {
		t.Fatalf("codex:terra should not be tracked under pin, got %+v", cb.Targets)
	}
	if cb.Targets["omp:glm53-flash"].State != StateClosed {
		t.Fatalf("expected omp:glm53-flash closed, got %+v", cb.Targets["omp:glm53-flash"])
	}
}

func TestRunnerPinnedTargetFailsWithoutFailover(t *testing.T) {
	home := t.TempDir()
	binDir := t.TempDir()
	workDir := t.TempDir()
	handoff := filepath.Join(t.TempDir(), "handoff.md")
	if err := os.WriteFile(handoff, []byte("# Task\n"), 0o644); err != nil {
		t.Fatal(err)
	}

	// Pinned candidate fails; the healthy fallback must never run.
	writeFakeCLI(t, binDir, "codex", `echo "rate limited" >&2; exit 1`)
	writeFakeCLI(t, binDir, "omp", `echo "should not run omp"; exit 0`)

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
		Target:       "codex:terra",
		Cwd:          workDir,
		Home:         home,
		TimeoutSec:   30,
		MaxFailovers: 2,
		Env:          testEnv(),
	})
	if err != nil {
		t.Fatalf("Run error: %v", err)
	}
	if res.Status != "failed" {
		t.Fatalf("status = %q, want failed (%+v)", res.Status, res)
	}
	if len(res.Attempts) != 1 || res.Attempts[0].TargetID != "codex:terra" {
		t.Fatalf("expected exactly the pinned failed attempt, got %+v", res.Attempts)
	}

	statusBytes, err := os.ReadFile(res.StatusFile)
	if err != nil {
		t.Fatal(err)
	}
	var st HandoffStatus
	if err := json.Unmarshal(statusBytes, &st); err != nil {
		t.Fatal(err)
	}
	if st.Status != "failed" || st.Target != "codex:terra" {
		t.Fatalf("unexpected status file: %+v", st)
	}
}

func TestRunnerUnknownTargetUnavailable(t *testing.T) {
	home := t.TempDir()
	binDir := t.TempDir()
	handoff := filepath.Join(t.TempDir(), "handoff.md")
	if err := os.WriteFile(handoff, []byte("# Task\n"), 0o644); err != nil {
		t.Fatal(err)
	}

	writeFakeCLI(t, binDir, "codex", `echo "should not run" >&2; exit 1`)

	t.Setenv("PATH", binDir+string(os.PathListSeparator)+os.Getenv("PATH"))

	setupDelegationConfig(t, home, "agy", `{
		"roles": {
			"implementer": [
				{"harness": "codex", "model": "terra"}
			]
		}
	}`)

	res, err := Run(context.Background(), RunOptions{
		Orchestrator: "agy",
		Role:         "implementer",
		Handoff:      handoff,
		Target:       "claude:sonnet",
		Cwd:          t.TempDir(),
		Home:         home,
		TimeoutSec:   30,
		Env:          testEnv(),
	})
	if err != nil {
		t.Fatalf("Run error: %v", err)
	}
	if res.Status != "unavailable" {
		t.Fatalf("status = %q, want unavailable (%+v)", res.Status, res)
	}
	if res.Source != "pinned" {
		t.Fatalf("source = %q, want pinned", res.Source)
	}
	if !strings.Contains(res.Reason, `requested target "claude:sonnet" is not available for role "implementer"`) {
		t.Fatalf("unexpected reason: %q", res.Reason)
	}
	if len(res.Attempts) != 0 {
		t.Fatalf("expected no attempts, got %+v", res.Attempts)
	}
	if len(res.Excluded) != 0 {
		t.Fatalf("expected no excluded candidates, got %+v", res.Excluded)
	}

	// Status file must not claim a run started.
	if _, err := os.Stat(statusFilePath(handoff)); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("status file should not exist, got err=%v", err)
	}
}

func TestRunnerClassifiesFailuresAndFailsOverOnDeterministic(t *testing.T) {
	home := t.TempDir()
	binDir := t.TempDir()
	workDir := t.TempDir()
	handoff := filepath.Join(t.TempDir(), "handoff.md")
	if err := os.WriteFile(handoff, []byte("# Task\n"), 0o644); err != nil {
		t.Fatal(err)
	}

	// codex fails with a deterministic model mistake; omp succeeds.
	writeFakeCLI(t, binDir, "codex", `echo 'Error: model "terra" is not supported'; exit 1`)
	writeFakeCLI(t, binDir, "omp", `echo '{"status":"ok"}'; exit 0`)

	t.Setenv("PATH", binDir+string(os.PathListSeparator)+os.Getenv("PATH"))

	setupDelegationConfig(t, home, "agy", `{
		"circuit_breaker": {"failure_threshold": 3, "cooldown_seconds": 300, "probe_timeout_seconds": 5},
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
		Env:          testEnv(),
	})
	if err != nil {
		t.Fatalf("Run error: %v", err)
	}
	if res.Status != "success" {
		t.Fatalf("status = %q, want success via failover (%+v)", res.Status, res)
	}
	if len(res.Attempts) != 2 {
		t.Fatalf("attempts = %d, want 2", len(res.Attempts))
	}
	first := res.Attempts[0]
	if first.TargetID != "codex:terra" || first.Status != "failed" {
		t.Fatalf("attempt 0 unexpected: %+v", first)
	}
	if first.ErrorKind != FailureKindDeterministic {
		t.Fatalf("error_kind = %q, want %q", first.ErrorKind, FailureKindDeterministic)
	}
	if first.ErrorSignature != "deterministic:model_not_supported" {
		t.Fatalf("error_signature = %q, want deterministic:model_not_supported", first.ErrorSignature)
	}
	if res.Attempts[1].TargetID != "omp:glm53-flash" || res.Attempts[1].Status != "success" {
		t.Fatalf("attempt 1 unexpected: %+v", res.Attempts[1])
	}

	// Deterministic failure trips the circuit even with threshold 3.
	cb, err := LoadCircuitStore(home, "agy")
	if err != nil {
		t.Fatal(err)
	}
	if cb.Targets["codex:terra"].State != StateOpen {
		t.Fatalf("expected codex:terra open after deterministic failure, got %+v", cb.Targets["codex:terra"])
	}
	if got := cb.Targets["codex:terra"].LastErrorSignature; got != "deterministic:model_not_supported" {
		t.Fatalf("circuit last_error_signature = %q", got)
	}
}

func TestRunnerTransientFailureRecordsKindAndSignature(t *testing.T) {
	home := t.TempDir()
	binDir := t.TempDir()
	workDir := t.TempDir()
	handoff := filepath.Join(t.TempDir(), "handoff.md")
	if err := os.WriteFile(handoff, []byte("# Task\n"), 0o644); err != nil {
		t.Fatal(err)
	}

	writeFakeCLI(t, binDir, "codex", `echo "HTTP 429 rate limit exceeded" >&2; exit 1`)
	writeFakeCLI(t, binDir, "omp", `echo '{"status":"ok"}'; exit 0`)

	t.Setenv("PATH", binDir+string(os.PathListSeparator)+os.Getenv("PATH"))

	setupDelegationConfig(t, home, "agy", `{
		"circuit_breaker": {"failure_threshold": 3, "cooldown_seconds": 300, "probe_timeout_seconds": 5},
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
		Env:          testEnv(),
	})
	if err != nil {
		t.Fatalf("Run error: %v", err)
	}
	if res.Status != "success" {
		t.Fatalf("status = %q, want success via failover", res.Status)
	}
	first := res.Attempts[0]
	if first.ErrorKind != FailureKindTransient {
		t.Fatalf("error_kind = %q, want %q", first.ErrorKind, FailureKindTransient)
	}
	if first.ErrorSignature != "transient:rate_limit" {
		t.Fatalf("error_signature = %q, want transient:rate_limit", first.ErrorSignature)
	}
	// threshold 3, single transient failure: circuit stays closed.
	cb, err := LoadCircuitStore(home, "agy")
	if err != nil {
		t.Fatal(err)
	}
	if cb.Targets["codex:terra"].State != StateClosed {
		t.Fatalf("expected codex:terra closed after one transient failure, got %+v", cb.Targets["codex:terra"])
	}
}

func TestRunnerNeverRetriesAlreadyTriedTarget(t *testing.T) {
	home := t.TempDir()
	binDir := t.TempDir()
	handoff := filepath.Join(t.TempDir(), "handoff.md")
	if err := os.WriteFile(handoff, []byte("# Task\n"), 0o644); err != nil {
		t.Fatal(err)
	}

	// Both fake CLIs append to a shared calls log; each candidate must be
	// invoked at most once even though failover happens.
	callCounter := filepath.Join(t.TempDir(), "calls.log")
	writeFakeCLI(t, binDir, "codex", `echo "codex attempt" >> "$CALLS_LOG"; echo boom >&2; exit 1`)
	writeFakeCLI(t, binDir, "omp", `echo "omp attempt" >> "$CALLS_LOG"; echo boom >&2; exit 1`)

	t.Setenv("PATH", binDir+string(os.PathListSeparator)+os.Getenv("PATH"))
	t.Setenv("CALLS_LOG", callCounter)

	setupDelegationConfig(t, home, "agy", `{
		"circuit_breaker": {"failure_threshold": 3, "cooldown_seconds": 300, "probe_timeout_seconds": 5},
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
		Cwd:          t.TempDir(),
		Home:         home,
		TimeoutSec:   30,
		MaxFailovers: 5,
		Env:          testEnv(),
	})
	if err != nil {
		t.Fatalf("Run error: %v", err)
	}
	if res.Status != "failed" {
		t.Fatalf("status = %q, want failed", res.Status)
	}

	seen := map[string]bool{}
	for _, a := range res.Attempts {
		if seen[a.TargetID] {
			t.Fatalf("target %s executed more than once: attempts=%+v", a.TargetID, res.Attempts)
		}
		seen[a.TargetID] = true
	}
	if len(res.Attempts) != 2 {
		t.Fatalf("attempts = %d, want exactly one per candidate", len(res.Attempts))
	}

	calls, err := os.ReadFile(callCounter)
	if err != nil {
		t.Fatalf("read calls log: %v", err)
	}
	lines := strings.Count(strings.TrimSpace(string(calls)), "\n") + 1
	if lines != 2 {
		t.Fatalf("fake CLIs invoked %d times, want 2 (one per distinct target)", lines)
	}
}

func TestHasHeadlessDeniedActions(t *testing.T) {
	tests := []struct {
		name   string
		output string
		want   bool
	}{
		{
			name:   "denied actions with empty response",
			output: `{"status":"SUCCESS","response":"","denied_actions":[{"action":"command","display_name":"Bash"}]}`,
			want:   true,
		},
		{
			name:   "denied actions across json lines",
			output: "noise line\n{\"type\":\"result\",\"response\":\"\",\"denied_actions\":[{\"action\":\"command\",\"display_name\":\"Bash\"}]}\nmore noise",
			want:   true,
		},
		{
			name:   "empty denied actions array",
			output: `{"status":"SUCCESS","response":"work done","denied_actions":[]}`,
			want:   false,
		},
		{
			name:   "absent denied actions",
			output: `{"status":"SUCCESS","response":"result text"}`,
			want:   false,
		},
		{
			name:   "non-empty response with denied actions",
			output: `{"status":"SUCCESS","response":"partial result","denied_actions":[{"action":"command","display_name":"Bash"}]}`,
			want:   false,
		},
		{
			name:   "non-json garbage",
			output: "not json at all {oops",
			want:   false,
		},
		{
			name:   "empty output",
			output: "",
			want:   false,
		},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			if got := hasHeadlessDeniedActions(tc.output); got != tc.want {
				t.Fatalf("hasHeadlessDeniedActions(%q) = %v, want %v", tc.output, got, tc.want)
			}
		})
	}
}

func TestRunnerAgyHeadlessDeniedActionsFailsOver(t *testing.T) {
	home := t.TempDir()
	binDir := t.TempDir()
	workDir := t.TempDir()
	handoff := filepath.Join(t.TempDir(), "handoff.md")
	if err := os.WriteFile(handoff, []byte("# Task\n"), 0o644); err != nil {
		t.Fatal(err)
	}

	// agy exits 0 but auto-denied every tool call (empty response).
	writeFakeCLI(t, binDir, "agy", `echo '{"status":"SUCCESS","response":"","denied_actions":[{"action":"command","display_name":"Bash"}]}'; exit 0`)
	writeFakeCLI(t, binDir, "omp", `echo '{"status":"ok"}'; exit 0`)

	t.Setenv("PATH", binDir+string(os.PathListSeparator)+os.Getenv("PATH"))

	setupDelegationConfig(t, home, "agy", `{
		"circuit_breaker": {"failure_threshold": 1, "cooldown_seconds": 300, "probe_timeout_seconds": 5},
		"roles": {
			"implementer": [
				{"harness": "agy", "model": "flash"},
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
		Env:          testEnv(),
	})
	if err != nil {
		t.Fatalf("Run error: %v", err)
	}
	if res.Status != "success" {
		t.Fatalf("status = %q, want success after failover (%+v)", res.Status, res)
	}
	if len(res.Attempts) != 2 {
		t.Fatalf("attempts = %d, want 2", len(res.Attempts))
	}
	if res.Attempts[0].TargetID != "agy:flash" || res.Attempts[0].Status != "failed" {
		t.Fatalf("attempt 0 unexpected: %+v", res.Attempts[0])
	}
	if res.Attempts[0].Error != "headless tool permission denied (denied_actions)" {
		t.Fatalf("attempt 0 error = %q, want headless denial", res.Attempts[0].Error)
	}
	if res.Attempts[1].TargetID != "omp:glm53-flash" || res.Attempts[1].Status != "success" {
		t.Fatalf("attempt 1 unexpected: %+v", res.Attempts[1])
	}

	// Exit-0 fake must be recorded as a circuit-breaker failure, not a success.
	cb, err := LoadCircuitStore(home, "agy")
	if err != nil {
		t.Fatal(err)
	}
	if cb.Targets["agy:flash"].State != StateOpen {
		t.Fatalf("expected agy:flash open after denial, got %+v", cb.Targets["agy:flash"])
	}
	if cb.Targets["omp:glm53-flash"].State != StateClosed {
		t.Fatalf("expected omp:glm53-flash closed, got %+v", cb.Targets["omp:glm53-flash"])
	}
}
