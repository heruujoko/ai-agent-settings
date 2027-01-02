package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"time"
)

const (
	DefaultRunTimeoutSec = 600
	DefaultMaxFailovers  = 3
)

type AttemptRecord struct {
	Attempt        int       `json:"attempt"`
	TargetID       string    `json:"target_id"`
	Candidate      Candidate `json:"candidate"`
	Source         string    `json:"source"`
	Status         string    `json:"status"` // "success" | "blocked" | "failed"
	ExitCode       int       `json:"exit_code"`
	OutputFile     string    `json:"output_file"`
	Error          string    `json:"error,omitempty"`
	ErrorKind      string    `json:"error_kind,omitempty"`
	ErrorSignature string    `json:"error_signature,omitempty"`
	StartedAt      string    `json:"started_at"`
	FinishedAt     string    `json:"finished_at"`
}

type HandoffStatus struct {
	Status         string          `json:"status"` // "running" | "success" | "blocked" | "failed"
	Orchestrator   string          `json:"orchestrator"`
	Role           string          `json:"role"`
	Handoff        string          `json:"handoff"`
	Attempt        int             `json:"attempt"`
	Target         string          `json:"target"`
	OutputFile     string          `json:"output_file,omitempty"`
	DirtyWorkspace bool            `json:"dirty_workspace"`
	Error          string          `json:"error,omitempty"`
	Attempts       []AttemptRecord `json:"attempts,omitempty"`
	UpdatedAt      string          `json:"updated_at"`
}

type RunOptions struct {
	Orchestrator string
	Role         string
	Handoff      string
	Task         string
	Target       string
	Selection    string
	ResumeNative bool
	Cwd          string
	Home         string
	TimeoutSec   int
	MaxFailovers int
	Probe        bool
	Env          map[string]string
	HTTPClient   *http.Client
	LookPathFn   func(string) (string, error)
	ProbeFn      func(string, time.Duration) error
	NowFn        func() time.Time
}

type RunResult struct {
	Status         string              `json:"status"` // "success" | "blocked" | "failed" | "unconfigured" | "unavailable"
	Selected       *Candidate          `json:"selected,omitempty"`
	Source         string              `json:"source,omitempty"`
	Reason         string              `json:"reason,omitempty"`
	Attempts       []AttemptRecord     `json:"attempts,omitempty"`
	Excluded       []ExcludedCandidate `json:"excluded,omitempty"`
	OutputFile     string              `json:"output_file,omitempty"`
	StatusFile     string              `json:"status_file,omitempty"`
	DirtyWorkspace bool                `json:"dirty_workspace"`
}

type gitSnapshot struct {
	head   string
	status string
}

func delegationEnv(baseEnv map[string]string, orchestrator, role string, c Candidate) []string {
	env := make(map[string]string, len(baseEnv)+3)
	for k, v := range baseEnv {
		env[k] = v
	}
	env["AGENT_STACK_DELEGATE_ORCHESTRATOR"] = strings.ToLower(strings.TrimSpace(orchestrator))
	env["AGENT_STACK_DELEGATE_ROLE"] = strings.ToLower(strings.TrimSpace(role))
	env["AGENT_STACK_DELEGATE_TARGET"] = c.TargetID()
	result := make([]string, 0, len(env))
	for k, v := range env {
		result = append(result, k+"="+v)
	}
	return result
}

func isReadOnlyRole(role string) bool {
	switch strings.ToLower(strings.TrimSpace(role)) {
	case "reviewer", "researcher", "planner":
		return true
	default:
		return false
	}
}

func defaultAgyMode(role string) string {
	if isReadOnlyRole(role) {
		return "plan"
	}
	return "accept-edits"
}

func defaultClaudePermMode(role string) string {
	if isReadOnlyRole(role) {
		return "plan"
	}
	return "acceptEdits"
}

// BuildCommand constructs the unmodified official CLI command for a candidate.
func BuildCommand(ctx context.Context, c Candidate, role, handoff, cwd string, timeoutSec int) (*exec.Cmd, error) {
	if timeoutSec <= 0 {
		timeoutSec = DefaultRunTimeoutSec
	}
	var cmd *exec.Cmd
	switch c.Harness {
	case "agy":
		mode := c.Mode
		if mode == "" {
			mode = defaultAgyMode(role)
		}
		prompt := fmt.Sprintf("Read %s and execute the task. Summarize files changed, verification results, and any blockers.", handoff)
		args := []string{
			"-p", prompt,
			"--model", c.Model,
			"--mode", mode,
			"--output-format", "json",
			"--print-timeout", fmt.Sprintf("%ds", timeoutSec),
		}
		if c.SkipPermissions {
			args = append(args, "--dangerously-skip-permissions")
		}
		cmd = exec.CommandContext(ctx, "agy", args...)
	case "codex":
		prompt := fmt.Sprintf("Read %s and execute the task. Report changed files, verification results, and blockers.", handoff)
		args := []string{"exec", "--model", c.Model, "--json", "--dangerously-bypass-approvals-and-sandbox"}
		if c.ReasoningEffort != "" {
			args = append(args, "-c", "model_reasoning_effort="+c.ReasoningEffort)
		}
		args = append(args, prompt)
		cmd = exec.CommandContext(ctx, "codex", args...)
	case "claude":
		permMode := c.PermissionMode
		if permMode == "" {
			permMode = defaultClaudePermMode(role)
		}
		prompt := fmt.Sprintf("Read %s and execute the task. Summarize files changed, verification results, and any blockers.", handoff)
		cmd = exec.CommandContext(
			ctx,
			"claude",
			"-p", prompt,
			"--model", c.Model,
			"--permission-mode", permMode,
			"--output-format", "json",
		)
	case "omp":
		prompt := fmt.Sprintf("Read %s and execute the task. Summarize files changed, verification results, and any blockers.", handoff)
		cmd = exec.CommandContext(
			ctx,
			"omp",
			"-p",
			"--model="+c.Model,
			"--mode=json",
			"--cwd="+cwd,
			"--no-session",
			prompt,
		)
	default:
		return nil, fmt.Errorf("unsupported harness %q", c.Harness)
	}

	if cwd != "" {
		cmd.Dir = cwd
	}
	return cmd, nil
}

var safeFileRe = regexp.MustCompile(`[^a-zA-Z0-9._-]+`)

func sanitizeFileComponent(s string) string {
	out := safeFileRe.ReplaceAllString(s, "_")
	out = strings.Trim(out, "._-")
	if out == "" {
		return "target"
	}
	return out
}

func outputFilePath(handoff string, c Candidate) string {
	return fmt.Sprintf("%s.%s-%s.out", handoff, sanitizeFileComponent(c.Harness), sanitizeFileComponent(c.Model))
}

func statusFilePath(handoff string) string {
	return handoff + ".status.json"
}

func writeHandoffStatus(path string, st HandoffStatus) error {
	data, err := json.MarshalIndent(st, "", "  ")
	if err != nil {
		return err
	}
	data = append(data, '\n')
	return atomicWriteFile(path, data, 0o644)
}

func captureGitSnapshot(cwd string) *gitSnapshot {
	if strings.TrimSpace(cwd) == "" {
		return nil
	}
	checkCmd := exec.Command("git", "-C", cwd, "rev-parse", "--is-inside-work-tree")
	out, err := checkCmd.Output()
	if err != nil || strings.TrimSpace(string(out)) != "true" {
		return nil
	}
	headOut, _ := exec.Command("git", "-C", cwd, "rev-parse", "HEAD").Output()
	statusOut, err := exec.Command("git", "-C", cwd, "status", "--porcelain").Output()
	if err != nil {
		return nil
	}
	return &gitSnapshot{
		head:   strings.TrimSpace(string(headOut)),
		status: string(statusOut),
	}
}

func snapshotChanged(before, after *gitSnapshot) bool {
	if before == nil || after == nil {
		return false
	}
	return before.head != after.head || before.status != after.status
}

var statusBlockedRe = regexp.MustCompile(`(?i)"?status"?\s*:\s*"?BLOCKED"?`)

// isBlockedOutput detects explicit checkout/branch/policy BLOCKED markers in raw or JSON-wrapped CLI output.
func isBlockedOutput(output string) bool {
	if hasBlockedLine(output) {
		return true
	}
	if statusBlockedRe.MatchString(output) {
		return true
	}
	// Inspect JSON-wrapped output (single JSON object or JSON lines).
	for _, line := range strings.Split(output, "\n") {
		trimmed := strings.TrimSpace(line)
		if !strings.HasPrefix(trimmed, "{") {
			continue
		}
		var obj any
		if err := json.Unmarshal([]byte(trimmed), &obj); err == nil {
			if jsonContainsBlocked(obj) {
				return true
			}
		}
	}
	var full any
	if err := json.Unmarshal([]byte(strings.TrimSpace(output)), &full); err == nil {
		if jsonContainsBlocked(full) {
			return true
		}
	}
	return false
}

func hasBlockedLine(text string) bool {
	for _, line := range strings.Split(text, "\n") {
		trimmed := strings.TrimSpace(line)
		if trimmed == "BLOCKED" || strings.HasPrefix(trimmed, "BLOCKED:") || strings.HasPrefix(trimmed, "BLOCKED ") {
			return true
		}
	}
	return false
}

func jsonContainsBlocked(v any) bool {
	switch val := v.(type) {
	case string:
		return hasBlockedLine(val) || statusBlockedRe.MatchString(val)
	case map[string]any:
		if st, ok := val["status"].(string); ok && strings.EqualFold(strings.TrimSpace(st), "BLOCKED") {
			return true
		}
		for _, child := range val {
			if jsonContainsBlocked(child) {
				return true
			}
		}
	case []any:
		for _, child := range val {
			if jsonContainsBlocked(child) {
				return true
			}
		}
	}
	return false
}

// headlessDeniedAction mirrors the per-action entries in agy's denied_actions array.
type headlessDeniedAction struct {
	Action      string `json:"action,omitempty"`
	DisplayName string `json:"display_name,omitempty"`
}

// hasHeadlessDeniedActions detects agy headless runs that exited 0 because every
// requested tool was auto-denied: JSON lines carry an empty "response" and a
// non-empty "denied_actions" array (e.g.
// {"status":"SUCCESS","response":"","denied_actions":[{"action":"command","display_name":"Bash"}]}).
func hasHeadlessDeniedActions(output string) bool {
	for _, line := range strings.Split(output, "\n") {
		trimmed := strings.TrimSpace(line)
		if !strings.HasPrefix(trimmed, "{") {
			continue
		}
		var obj struct {
			Response      string                 `json:"response"`
			DeniedActions []headlessDeniedAction `json:"denied_actions"`
		}
		if err := json.Unmarshal([]byte(trimmed), &obj); err != nil {
			continue
		}
		if obj.Response == "" && len(obj.DeniedActions) > 0 {
			return true
		}
	}
	return false
}

// Run executes the routing, subprocess invocation, circuit-breaker updates, and failover loop.
func Run(ctx context.Context, opts RunOptions) (RunResult, error) {
	if err := ValidateHarness(opts.Orchestrator); err != nil {
		return RunResult{}, err
	}
	if strings.TrimSpace(opts.Role) == "" {
		return RunResult{}, errors.New("--role is required")
	}
	if strings.TrimSpace(opts.Handoff) == "" {
		return RunResult{}, errors.New("--handoff is required")
	}
	unlock, err := lockHandoff(opts.Handoff)
	if err != nil {
		return RunResult{}, err
	}
	defer unlock()
	if _, err := os.Lstat(nativePath(opts.Handoff)); err == nil && !opts.ResumeNative {
		return RunResult{}, errors.New("native attempt already reserved for handoff; automatic replay is forbidden")
	} else if err != nil && !errors.Is(err, os.ErrNotExist) {
		return RunResult{}, fmt.Errorf("check native attempt: %w", err)
	}
	if opts.ResumeNative && (opts.Target != "" || opts.Selection != "") {
		return RunResult{}, errors.New("--resume-native cannot be combined with --target or --selection")
	}
	if opts.Target != "" && opts.Selection != "" {
		return RunResult{}, errors.New("--selection and --target are mutually exclusive")
	}
	cwd := opts.Cwd
	if strings.TrimSpace(cwd) == "" {
		var err error
		cwd, err = os.Getwd()
		if err != nil {
			return RunResult{}, fmt.Errorf("cannot determine cwd: %w", err)
		}
	}
	env := opts.Env
	if env == nil {
		env = EnvironMap()
	}
	nowFn := opts.NowFn
	if nowFn == nil {
		nowFn = time.Now
	}
	lookPathFn := opts.LookPathFn
	if lookPathFn == nil {
		lookPathFn = exec.LookPath
	}
	var probeFn func(string, time.Duration) error
	if opts.Probe {
		probeFn = opts.ProbeFn
		if probeFn == nil {
			probeFn = DefaultProbeFn
		}
	}
	timeoutSec := opts.TimeoutSec
	if timeoutSec <= 0 {
		timeoutSec = DefaultRunTimeoutSec
	}
	maxFailovers := opts.MaxFailovers
	if maxFailovers < 0 {
		maxFailovers = 0
	}

	cfg, _, err := LoadConfig(opts.Home, opts.Orchestrator, env)
	if err != nil {
		if errors.Is(err, ErrNotConfigured) {
			return RunResult{
				Status: "unconfigured",
				Source: "native",
				Reason: "delegation.json not found for orchestrator",
			}, nil
		}
		return RunResult{}, err
	}

	candidates := cfg.Roles[opts.Role]
	if len(candidates) == 0 {
		return RunResult{
			Status: "unconfigured",
			Source: "native",
			Reason: fmt.Sprintf("role %q not configured in delegation.json", opts.Role),
		}, nil
	}

	store, err := LoadCircuitStore(opts.Home, opts.Orchestrator)
	if err != nil {
		return RunResult{}, err
	}

	healthy, excluded, modified := FilterCandidates(candidates, store, cfg.CircuitBreaker, nowFn(), lookPathFn, probeFn)
	if modified {
		if err := SaveCircuitStore(opts.Home, opts.Orchestrator, store); err != nil {
			return RunResult{}, err
		}
	}

	if len(healthy) == 0 {
		return RunResult{
			Status:   "unavailable",
			Source:   "none",
			Reason:   "no healthy candidates available",
			Excluded: excluded,
		}, nil
	}
	if opts.ResumeNative {
		if maxFailovers == 0 {
			return RunResult{Status: "unavailable", Source: "native-continuation", Reason: "native attempt exhausted failover budget"}, nil
		}
		previous, err := consumeNativeContinuation(opts.Handoff, opts.Orchestrator, opts.Role, cwd, opts.Home)
		if err != nil {
			return RunResult{}, err
		}
		remaining := healthy[:0]
		for _, h := range healthy {
			if h.TargetID != previous {
				remaining = append(remaining, h)
			}
		}
		healthy = remaining
		if len(healthy) == 0 {
			return RunResult{Status: "unavailable", Source: "native-continuation", Reason: "no untried healthy candidates", Excluded: excluded}, nil
		}
		// Moving from the native attempt to the next candidate consumes one
		// failover from the same bounded budget as subprocess attempts.
		maxFailovers--
	}

	statusFile := statusFilePath(opts.Handoff)
	var first *HealthyCandidate
	if opts.Selection != "" {
		data, err := os.ReadFile(opts.Selection)
		if err != nil {
			return RunResult{}, fmt.Errorf("read selection: %w", err)
		}
		var route RouteOutput
		if err := json.Unmarshal(data, &route); err != nil {
			return RunResult{}, fmt.Errorf("invalid selection: %w", err)
		}
		if route.Status != "ok" || route.Selected == nil || route.Orchestrator != opts.Orchestrator || route.Role != opts.Role || route.TargetID != route.Selected.TargetID() {
			return RunResult{}, errors.New("selection does not match orchestrator, role, or candidate")
		}
		for _, h := range healthy {
			if h.TargetID == route.TargetID && h.Candidate == *route.Selected {
				copy := h
				first = &copy
				break
			}
		}
		if first == nil {
			return RunResult{Status: "unavailable", Source: "selection", Reason: "selected candidate changed or is unavailable", Excluded: excluded}, nil
		}
	}
	// Optional target pin: --target restricts execution to one configured healthy
	// candidate with no failover to the role's other candidates.
	pinnedSource := ""
	remaining := append([]HealthyCandidate(nil), healthy...)
	if pinnedTarget := strings.TrimSpace(opts.Target); pinnedTarget != "" {
		found := false
		for _, h := range remaining {
			if h.TargetID == pinnedTarget {
				remaining = []HealthyCandidate{h}
				pinnedSource = "pinned"
				found = true
				break
			}
		}
		if !found {
			return RunResult{
				Status:   "unavailable",
				Source:   "pinned",
				Reason:   fmt.Sprintf("requested target %q is not available for role %q", pinnedTarget, opts.Role),
				Excluded: excluded,
			}, nil
		}
	}
	attempts := make([]AttemptRecord, 0, len(remaining))
	failovers := 0
	// Defensive loop guard: a target is executed at most once per Run, no matter
	// what selection or failover path produces it.
	triedTargets := map[string]bool{}

	for len(remaining) > 0 {
		var sel SelectResult
		if first != nil {
			sel = SelectResult{Selected: *first, Source: "selection", Reason: "previously selected candidate"}
			first = nil
		} else {
			sel = SelectTarget(ctx, opts.Orchestrator, opts.Role, opts.Task, cwd, remaining, env, opts.HTTPClient)
		}
		chosen := sel.Selected
		if chosen.TargetID == "" {
			break
		}
		if triedTargets[chosen.TargetID] {
			// Selection returned an already-tried target: drop it and continue
			// with the rest; if nothing distinct remains the run ends failed.
			next := make([]HealthyCandidate, 0, len(remaining)-1)
			for _, h := range remaining {
				if h.TargetID != chosen.TargetID {
					next = append(next, h)
				}
			}
			remaining = next
			continue
		}
		triedTargets[chosen.TargetID] = true
		// A pinned run keeps Source "pinned" on every record regardless of the
		// internal selection path (single candidate -> "single").
		source := sel.Source
		if pinnedSource != "" {
			source = pinnedSource
		}
		attemptNum := len(attempts) + 1
		outFile := outputFilePath(opts.Handoff, chosen.Candidate)
		startedAt := nowFn().UTC()

		if err := writeHandoffStatus(statusFile, HandoffStatus{
			Status:       "running",
			Orchestrator: opts.Orchestrator,
			Role:         opts.Role,
			Handoff:      opts.Handoff,
			Attempt:      attemptNum,
			Target:       chosen.TargetID,
			OutputFile:   outFile,
			Attempts:     attempts,
			UpdatedAt:    startedAt.Format(time.RFC3339),
		}); err != nil {
			return RunResult{}, fmt.Errorf("write status file %s: %w", statusFile, err)
		}

		beforeSnap := captureGitSnapshot(cwd)

		runCtx, cancel := context.WithTimeout(ctx, time.Duration(timeoutSec)*time.Second)
		cmd, err := BuildCommand(runCtx, chosen.Candidate, opts.Role, opts.Handoff, cwd, timeoutSec)
		if err != nil {
			cancel()
			return RunResult{}, err
		}
		cmd.Env = delegationEnv(env, opts.Orchestrator, opts.Role, chosen.Candidate)

		rawOut, execErr := cmd.CombinedOutput()
		cancel()
		finishedAt := nowFn().UTC()

		if err := os.MkdirAll(filepath.Dir(outFile), 0o755); err != nil {
			return RunResult{}, fmt.Errorf("create output dir: %w", err)
		}
		if err := os.WriteFile(outFile, rawOut, 0o644); err != nil {
			return RunResult{}, fmt.Errorf("write output file %s: %w", outFile, err)
		}

		exitCode := 0
		errMsg := ""
		if execErr != nil {
			if errors.Is(runCtx.Err(), context.DeadlineExceeded) {
				exitCode = 124
				errMsg = fmt.Sprintf("command timed out after %ds", timeoutSec)
			} else {
				var exitErr *exec.ExitError
				if errors.As(execErr, &exitErr) {
					exitCode = exitErr.ExitCode()
				} else {
					exitCode = 1
				}
				errMsg = execErr.Error()
			}
		}

		outStr := string(rawOut)
		selectedCopy := chosen.Candidate

		// 2b. Exit 0 but agy auto-denied all tool use in headless mode: no real
		// work was done ("response" empty, "denied_actions" non-empty). Treat as a
		// failed attempt so the circuit breaker and failover logic apply normally.
		if execErr == nil && chosen.Candidate.Harness == "agy" && hasHeadlessDeniedActions(outStr) {
			execErr = errors.New("headless tool permission denied (denied_actions)")
			errMsg = execErr.Error()
		}

		// 1. Checkout/policy BLOCKED -> do NOT trip circuit breaker, do NOT fail over.
		if isBlockedOutput(outStr) {
			rec := AttemptRecord{
				Attempt:    attemptNum,
				TargetID:   chosen.TargetID,
				Candidate:  chosen.Candidate,
				Source:     source,
				Status:     "blocked",
				ExitCode:   exitCode,
				OutputFile: outFile,
				Error:      "delegate reported BLOCKED",
				StartedAt:  startedAt.Format(time.RFC3339),
				FinishedAt: finishedAt.Format(time.RFC3339),
			}
			attempts = append(attempts, rec)
			_ = writeHandoffStatus(statusFile, HandoffStatus{
				Status:         "blocked",
				Orchestrator:   opts.Orchestrator,
				Role:           opts.Role,
				Handoff:        opts.Handoff,
				Attempt:        attemptNum,
				Target:         chosen.TargetID,
				OutputFile:     outFile,
				DirtyWorkspace: false,
				Error:          rec.Error,
				Attempts:       attempts,
				UpdatedAt:      finishedAt.Format(time.RFC3339),
			})
			return RunResult{
				Status:         "blocked",
				Selected:       &selectedCopy,
				Source:         source,
				Reason:         "delegate reported BLOCKED; stopped without failover",
				Attempts:       attempts,
				Excluded:       excluded,
				OutputFile:     outFile,
				StatusFile:     statusFile,
				DirtyWorkspace: false,
			}, nil
		}

		// 2. Exit 0 -> success!
		if execErr == nil {
			store.RecordSuccess(chosen.TargetID, finishedAt)
			if err := SaveCircuitStore(opts.Home, opts.Orchestrator, store); err != nil {
				return RunResult{}, err
			}
			rec := AttemptRecord{
				Attempt:    attemptNum,
				TargetID:   chosen.TargetID,
				Candidate:  chosen.Candidate,
				Source:     source,
				Status:     "success",
				ExitCode:   0,
				OutputFile: outFile,
				StartedAt:  startedAt.Format(time.RFC3339),
				FinishedAt: finishedAt.Format(time.RFC3339),
			}
			attempts = append(attempts, rec)
			_ = writeHandoffStatus(statusFile, HandoffStatus{
				Status:         "success",
				Orchestrator:   opts.Orchestrator,
				Role:           opts.Role,
				Handoff:        opts.Handoff,
				Attempt:        attemptNum,
				Target:         chosen.TargetID,
				OutputFile:     outFile,
				DirtyWorkspace: false,
				Attempts:       attempts,
				UpdatedAt:      finishedAt.Format(time.RFC3339),
			})
			return RunResult{
				Status:         "success",
				Selected:       &selectedCopy,
				Source:         source,
				Reason:         sel.Reason,
				Attempts:       attempts,
				Excluded:       excluded,
				OutputFile:     outFile,
				StatusFile:     statusFile,
				DirtyWorkspace: false,
			}, nil
		}

		// 3. Failure (transient or deterministic) -> classify and record in the
		// circuit breaker. Deterministic mistakes and exact signature repeats trip
		// the circuit immediately, so the same mistake is never retried.
		kind, sig := ClassifyFailure(errMsg, outStr)
		store.RecordClassifiedFailure(chosen.TargetID, errMsg, kind, sig, cfg.CircuitBreaker.FailureThreshold, finishedAt)
		if err := SaveCircuitStore(opts.Home, opts.Orchestrator, store); err != nil {
			return RunResult{}, err
		}

		rec := AttemptRecord{
			Attempt:        attemptNum,
			TargetID:       chosen.TargetID,
			Candidate:      chosen.Candidate,
			Source:         source,
			Status:         "failed",
			ExitCode:       exitCode,
			OutputFile:     outFile,
			Error:          errMsg,
			ErrorKind:      kind,
			ErrorSignature: sig,
			StartedAt:      startedAt.Format(time.RFC3339),
			FinishedAt:     finishedAt.Format(time.RFC3339),
		}
		attempts = append(attempts, rec)

		// Dirty-workspace failover guard.
		afterSnap := captureGitSnapshot(cwd)
		if snapshotChanged(beforeSnap, afterSnap) {
			reason := "workspace modified before failure; refusing automatic failover"
			_ = writeHandoffStatus(statusFile, HandoffStatus{
				Status:         "failed",
				Orchestrator:   opts.Orchestrator,
				Role:           opts.Role,
				Handoff:        opts.Handoff,
				Attempt:        attemptNum,
				Target:         chosen.TargetID,
				OutputFile:     outFile,
				DirtyWorkspace: true,
				Error:          reason,
				Attempts:       attempts,
				UpdatedAt:      finishedAt.Format(time.RFC3339),
			})
			return RunResult{
				Status:         "failed",
				Selected:       &selectedCopy,
				Source:         source,
				Reason:         reason,
				Attempts:       attempts,
				Excluded:       excluded,
				OutputFile:     outFile,
				StatusFile:     statusFile,
				DirtyWorkspace: true,
			}, nil
		}

		// Remove failed candidate from remaining list.
		nextRemaining := make([]HealthyCandidate, 0, len(remaining)-1)
		for _, h := range remaining {
			if h.TargetID != chosen.TargetID {
				nextRemaining = append(nextRemaining, h)
			}
		}
		remaining = nextRemaining

		if len(remaining) == 0 || failovers >= maxFailovers {
			_ = writeHandoffStatus(statusFile, HandoffStatus{
				Status:         "failed",
				Orchestrator:   opts.Orchestrator,
				Role:           opts.Role,
				Handoff:        opts.Handoff,
				Attempt:        attemptNum,
				Target:         chosen.TargetID,
				OutputFile:     outFile,
				DirtyWorkspace: false,
				Error:          errMsg,
				Attempts:       attempts,
				UpdatedAt:      finishedAt.Format(time.RFC3339),
			})
			return RunResult{
				Status:         "failed",
				Selected:       &selectedCopy,
				Source:         source,
				Reason:         errMsg,
				Attempts:       attempts,
				Excluded:       excluded,
				OutputFile:     outFile,
				StatusFile:     statusFile,
				DirtyWorkspace: false,
			}, nil
		}

		failovers++
	}

	return RunResult{
		Status:   "unavailable",
		Source:   "none",
		Reason:   "no healthy candidates remaining",
		Attempts: attempts,
		Excluded: excluded,
	}, nil
}
