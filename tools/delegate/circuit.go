package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"
)

const (
	StateClosed   = "closed"
	StateOpen     = "open"
	StateHalfOpen = "half_open"
)

// Failure classification kinds: deterministic mistakes must never be retried,
// transient failures follow the normal threshold/cooldown behavior.
const (
	FailureKindTransient     = "transient"
	FailureKindDeterministic = "deterministic"
)

// failurePattern is one normalized (lowercase) substring rule mapping an error
// class to a stable signature key (e.g. "model_not_found", "auth").
type failurePattern struct {
	substr string
	sigKey string
}

// deterministicPatterns lists substrings that identify a deterministic/mistake
// failure: retrying the same command cannot fix these.
var deterministicPatterns = []failurePattern{
	// Model errors.
	{substr: "model not found", sigKey: "model_not_found"},
	{substr: "model_not_found", sigKey: "model_not_found"},
	{substr: "not supported", sigKey: "model_not_supported"},
	{substr: "unknown model", sigKey: "model_not_found"},
	{substr: "invalid model", sigKey: "model_not_found"},
	// Permission / headless denial.
	{substr: "denied_actions", sigKey: "permission_denied"},
	{substr: "headless tool permission denied", sigKey: "permission_denied"},
	// CLI usage / flag errors.
	{substr: "unknown flag", sigKey: "cli_flag"},
	{substr: "flag provided but not defined", sigKey: "cli_flag"},
	{substr: "invalid argument", sigKey: "cli_flag"},
	{substr: "unexpected argument", sigKey: "cli_flag"},
	// Auth / credential errors.
	{substr: "unauthorized", sigKey: "auth"},
	{substr: "invalid api key", sigKey: "auth"},
	{substr: "authentication failed", sigKey: "auth"},
	{substr: "401", sigKey: "auth"},
	{substr: "403 forbidden", sigKey: "auth"},
}

// transientPatterns lists common transient classes so recurring but distinct
// error messages collapse to the same stable signature (used by the
// repeat-failure loop guard in RecordClassifiedFailure).
var transientPatterns = []failurePattern{
	{substr: "timeout", sigKey: "timeout"},
	{substr: "timed out", sigKey: "timeout"},
	{substr: "rate limit", sigKey: "rate_limit"},
	{substr: "rate_limit", sigKey: "rate_limit"},
	{substr: "429", sigKey: "rate_limit"},
}

// ClassifyFailure inspects a failure's error message and captured output and
// returns (kind, signature). Deterministic mistake patterns (bad model name,
// permission denial, CLI flag misuse, bad credentials) return
// "deterministic:<key>"; everything else returns "transient:<normalized error>".
// Normalization is lowercase + whitespace-collapsed so signatures are stable
// across runs with the same failure. The transient signature is derived from
// the error message alone (output is too volatile to compare reliably);
// deterministic matching scans both message and output.
func ClassifyFailure(errMsg, output string) (kind string, signature string) {
	combined := normalizeFailureText(errMsg + "\n" + output)

	for _, p := range deterministicPatterns {
		if strings.Contains(combined, p.substr) {
			return FailureKindDeterministic, "deterministic:" + p.sigKey
		}
	}

	// Transient: common classes collapse to stable keys; otherwise keep a short
	// stable prefix of the normalized error.
	for _, p := range transientPatterns {
		if strings.Contains(combined, p.substr) {
			return FailureKindTransient, "transient:" + p.sigKey
		}
	}
	short := normalizeFailureText(errMsg)
	if short == "" {
		short = normalizeFailureText(output)
	}
	if len(short) > 80 {
		short = short[:80]
	}
	return FailureKindTransient, "transient:" + short
}

// normalizeFailureText lowercases and collapses all whitespace runs to single
// spaces, so repeated occurrences of the same failure produce equal text.
func normalizeFailureText(s string) string {
	return strings.Join(strings.Fields(strings.ToLower(s)), " ")
}

type TargetState struct {
	State               string `json:"state"`
	ConsecutiveFailures int    `json:"consecutive_failures"`
	OpenedAt            string `json:"opened_at,omitempty"`
	LastError           string `json:"last_error,omitempty"`
	LastErrorKind       string `json:"last_error_kind,omitempty"`
	LastErrorSignature  string `json:"last_error_signature,omitempty"`
	LastCheckedAt       string `json:"last_checked_at,omitempty"`
}

type CircuitStore struct {
	Targets map[string]*TargetState `json:"targets"`
}

type HealthyCandidate struct {
	Candidate    Candidate `json:"candidate"`
	TargetID     string    `json:"target_id"`
	CircuitState string    `json:"circuit_state"`
}

type ExcludedCandidate struct {
	Candidate Candidate `json:"candidate"`
	TargetID  string    `json:"target_id"`
	Reason    string    `json:"reason"`
}

func NewCircuitStore() *CircuitStore {
	return &CircuitStore{
		Targets: make(map[string]*TargetState),
	}
}

// CircuitPath returns <StoreDir(home, orchestrator)>/circuit-breaker.json.
func CircuitPath(home, orchestrator string) (string, error) {
	store, err := StoreDir(home, orchestrator)
	if err != nil {
		return "", err
	}
	p := filepath.Join(store, "circuit-breaker.json")
	if err := checkNotSymlink(p); err != nil {
		return "", err
	}
	return p, nil
}

// LoadCircuitStore loads the orchestrator's circuit-breaker.json.
// Missing file returns an empty initialized store.
func LoadCircuitStore(home, orchestrator string) (*CircuitStore, error) {
	p, err := CircuitPath(home, orchestrator)
	if err != nil {
		return nil, err
	}
	data, err := os.ReadFile(p)
	if err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return NewCircuitStore(), nil
		}
		return nil, fmt.Errorf("read circuit store %s: %w", p, err)
	}
	var store CircuitStore
	if err := json.Unmarshal(data, &store); err != nil {
		return nil, fmt.Errorf("parse circuit store %s: %w", p, err)
	}
	if store.Targets == nil {
		store.Targets = make(map[string]*TargetState)
	}
	return &store, nil
}

// SaveCircuitStore atomically writes circuit-breaker.json inside the orchestrator's store dir.
func SaveCircuitStore(home, orchestrator string, store *CircuitStore) error {
	dir, err := StoreDir(home, orchestrator)
	if err != nil {
		return err
	}
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return fmt.Errorf("create store dir %s: %w", dir, err)
	}
	// Re-verify no symlinks were introduced.
	if _, err := StoreDir(home, orchestrator); err != nil {
		return err
	}
	path := filepath.Join(dir, "circuit-breaker.json")
	if store == nil {
		store = NewCircuitStore()
	}
	if store.Targets == nil {
		store.Targets = make(map[string]*TargetState)
	}
	data, err := json.MarshalIndent(store, "", "  ")
	if err != nil {
		return fmt.Errorf("marshal circuit store: %w", err)
	}
	data = append(data, '\n')
	return atomicWriteFile(path, data, 0o600)
}

// atomicWriteFile writes data to a temporary file in the same directory and renames it into place.
// Refuses to write if path is a symlink.
func atomicWriteFile(path string, data []byte, perm os.FileMode) error {
	if err := checkNotSymlink(path); err != nil {
		return err
	}
	dir := filepath.Dir(path)
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return fmt.Errorf("create directory %s: %w", dir, err)
	}
	tmp, err := os.CreateTemp(dir, "."+filepath.Base(path)+"-*.tmp")
	if err != nil {
		return fmt.Errorf("create temp file in %s: %w", dir, err)
	}
	tmpPath := tmp.Name()
	cleanup := true
	defer func() {
		if cleanup {
			_ = os.Remove(tmpPath)
		}
	}()

	if _, err := tmp.Write(data); err != nil {
		_ = tmp.Close()
		return fmt.Errorf("write temp file: %w", err)
	}
	if err := tmp.Sync(); err != nil {
		_ = tmp.Close()
		return fmt.Errorf("sync temp file: %w", err)
	}
	if err := tmp.Close(); err != nil {
		return fmt.Errorf("close temp file: %w", err)
	}
	if err := os.Chmod(tmpPath, perm); err != nil {
		return fmt.Errorf("chmod temp file: %w", err)
	}
	if err := os.Rename(tmpPath, path); err != nil {
		return fmt.Errorf("rename temp file to %s: %w", path, err)
	}
	cleanup = false
	return nil
}

// DefaultProbeFn executes `<binary> --version` with the configured probe timeout.
func DefaultProbeFn(binary string, timeout time.Duration) error {
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()
	cmd := exec.CommandContext(ctx, binary, "--version")
	out, err := cmd.CombinedOutput()
	if err != nil {
		if ctx.Err() != nil {
			return fmt.Errorf("probe timeout after %s", timeout)
		}
		return fmt.Errorf("%v (%s)", err, trimSnippet(string(out), 160))
	}
	return nil
}

// FilterCandidates performs pre-flight binary lookup and circuit-breaker filtering.
// Returns healthy candidates, excluded candidates, and whether store was mutated.
func FilterCandidates(
	candidates []Candidate,
	store *CircuitStore,
	cbCfg CircuitBreakerConfig,
	now time.Time,
	lookPathFn func(string) (string, error),
	probeFn func(string, time.Duration) error,
) ([]HealthyCandidate, []ExcludedCandidate, bool) {
	if store == nil {
		store = NewCircuitStore()
	}
	if store.Targets == nil {
		store.Targets = make(map[string]*TargetState)
	}
	if lookPathFn == nil {
		lookPathFn = exec.LookPath
	}

	healthy := make([]HealthyCandidate, 0, len(candidates))
	excluded := make([]ExcludedCandidate, 0)
	modified := false

	cooldown := time.Duration(cbCfg.CooldownSeconds) * time.Second
	probeTimeout := time.Duration(cbCfg.ProbeTimeoutSeconds) * time.Second
	nowStr := now.UTC().Format(time.RFC3339)

	for _, c := range candidates {
		tid := c.TargetID()
		if _, err := lookPathFn(c.Harness); err != nil {
			excluded = append(excluded, ExcludedCandidate{
				Candidate: c,
				TargetID:  tid,
				Reason:    "binary not found",
			})
			continue
		}

		st := store.Targets[tid]
		effectiveState := StateClosed

		if st != nil && st.State == StateOpen {
			openedAt, parseErr := time.Parse(time.RFC3339, st.OpenedAt)
			if parseErr == nil {
				until := openedAt.Add(cooldown)
				if now.Before(until) {
					excluded = append(excluded, ExcludedCandidate{
						Candidate: c,
						TargetID:  tid,
						Reason:    fmt.Sprintf("circuit open until %s", until.UTC().Format(time.RFC3339)),
					})
					continue
				}
			}
			// Cooldown elapsed -> transition to half_open.
			effectiveState = StateHalfOpen
			if probeFn != nil {
				if err := probeFn(c.Harness, probeTimeout); err != nil {
					st.State = StateOpen
					st.OpenedAt = nowStr
					st.LastError = fmt.Sprintf("probe failed: %v", err)
					st.LastCheckedAt = nowStr
					modified = true
					excluded = append(excluded, ExcludedCandidate{
						Candidate: c,
						TargetID:  tid,
						Reason:    fmt.Sprintf("probe failed: %v", err),
					})
					continue
				}
			}
			st.State = StateHalfOpen
			st.LastCheckedAt = nowStr
			modified = true
		} else if st != nil && st.State == StateHalfOpen {
			effectiveState = StateHalfOpen
			if probeFn != nil {
				if err := probeFn(c.Harness, probeTimeout); err != nil {
					st.State = StateOpen
					st.OpenedAt = nowStr
					st.LastError = fmt.Sprintf("probe failed: %v", err)
					st.LastCheckedAt = nowStr
					modified = true
					excluded = append(excluded, ExcludedCandidate{
						Candidate: c,
						TargetID:  tid,
						Reason:    fmt.Sprintf("probe failed: %v", err),
					})
					continue
				}
			}
			st.LastCheckedAt = nowStr
			modified = true
		}

		healthy = append(healthy, HealthyCandidate{
			Candidate:    c,
			TargetID:     tid,
			CircuitState: effectiveState,
		})
	}

	return healthy, excluded, modified
}

// RecordSuccess resets a target's circuit state to closed.
func (s *CircuitStore) RecordSuccess(targetID string, now time.Time) {
	if s.Targets == nil {
		s.Targets = make(map[string]*TargetState)
	}
	s.Targets[targetID] = &TargetState{
		State:               StateClosed,
		ConsecutiveFailures: 0,
		OpenedAt:            "",
		LastError:           "",
		LastErrorKind:       "",
		LastErrorSignature:  "",
		LastCheckedAt:       now.UTC().Format(time.RFC3339),
	}
}

// RecordFailure records a transient/availability failure for targetID.
// If consecutive failures reach threshold, or the previous state was half_open,
// the circuit transitions to open.
func (s *CircuitStore) RecordFailure(targetID, errMsg string, threshold int, now time.Time) {
	s.RecordClassifiedFailure(targetID, errMsg, FailureKindTransient, "", threshold, now)
}

// RecordClassifiedFailure records a classified failure for targetID. The circuit
// trips to open immediately when any of the following holds:
//  1. kind == FailureKindDeterministic — never retry a config/model/permission/
//     flag/credential mistake; a cooldown probe cannot fix it either.
//  2. A previous failure on this target carried the exact same non-empty
//     signature — repeating an identical failure proves the retry loop adds
//     nothing.
//  3. The previous state was half_open, or consecutive failures reached
//     threshold (classic availability circuit-breaker rule).
func (s *CircuitStore) RecordClassifiedFailure(targetID, errMsg, kind, signature string, threshold int, now time.Time) {
	if s.Targets == nil {
		s.Targets = make(map[string]*TargetState)
	}
	if threshold <= 0 {
		threshold = DefaultFailureThreshold
	}
	st, ok := s.Targets[targetID]
	if !ok || st == nil {
		st = &TargetState{State: StateClosed}
		s.Targets[targetID] = st
	}
	prevState := st.State
	prevSignature := st.LastErrorSignature
	st.ConsecutiveFailures++
	st.LastError = errMsg
	st.LastErrorKind = kind
	st.LastErrorSignature = signature
	st.LastCheckedAt = now.UTC().Format(time.RFC3339)

	// Compare against the previous failure's signature captured BEFORE this
	// write; prevSignature non-empty implies this is at least the 2nd
	// consecutive failure since the last success.
	trip := prevState == StateHalfOpen || st.ConsecutiveFailures >= threshold ||
		kind == FailureKindDeterministic ||
		(signature != "" && prevSignature != "" && signature == prevSignature)
	if trip {
		st.State = StateOpen
		st.OpenedAt = now.UTC().Format(time.RFC3339)
	} else if st.State == "" {
		st.State = StateClosed
	}
}

// Reset clears one target (if targetID != "") or all targets (if targetID == "").
func (s *CircuitStore) Reset(targetID string) {
	if s.Targets == nil {
		s.Targets = make(map[string]*TargetState)
		return
	}
	if targetID == "" {
		s.Targets = make(map[string]*TargetState)
		return
	}
	delete(s.Targets, targetID)
}

func trimSnippet(s string, maxLen int) string {
	if len(s) <= maxLen {
		return s
	}
	return s[:maxLen] + "..."
}
