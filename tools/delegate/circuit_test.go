package main

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestCircuitBreakerStateMachine(t *testing.T) {
	cbCfg := CircuitBreakerConfig{
		FailureThreshold:    2,
		CooldownSeconds:     300,
		ProbeTimeoutSeconds: 5,
	}
	store := NewCircuitStore()
	c1 := Candidate{Harness: "codex", Model: "terra"}
	c2 := Candidate{Harness: "omp", Model: "glm53-flash"}
	candidates := []Candidate{c1, c2}

	lookAll := func(bin string) (string, error) { return "/usr/local/bin/" + bin, nil }
	t0 := time.Date(2026, 12, 3, 12, 0, 0, 0, time.UTC)

	// 1. Initially both healthy & closed.
	healthy, excluded, _ := FilterCandidates(candidates, store, cbCfg, t0, lookAll, nil)
	if len(healthy) != 2 || len(excluded) != 0 {
		t.Fatalf("initial: healthy=%d excluded=%d, want 2/0", len(healthy), len(excluded))
	}

	// 2. First failure -> still closed (below threshold 2).
	store.RecordFailure(c1.TargetID(), "HTTP 429", cbCfg.FailureThreshold, t0)
	if st := store.Targets[c1.TargetID()]; st.State != StateClosed || st.ConsecutiveFailures != 1 {
		t.Fatalf("after 1st failure: %+v", st)
	}

	// 3. Second failure -> transitions to open.
	t1 := t0.Add(10 * time.Second)
	store.RecordFailure(c1.TargetID(), "HTTP 503", cbCfg.FailureThreshold, t1)
	if st := store.Targets[c1.TargetID()]; st.State != StateOpen || st.ConsecutiveFailures != 2 {
		t.Fatalf("after 2nd failure: %+v", st)
	}

	// 4. During cooldown -> c1 excluded, c2 healthy.
	t2 := t1.Add(60 * time.Second)
	healthy, excluded, _ = FilterCandidates(candidates, store, cbCfg, t2, lookAll, nil)
	if len(healthy) != 1 || healthy[0].TargetID != c2.TargetID() {
		t.Fatalf("during cooldown healthy=%+v", healthy)
	}
	if len(excluded) != 1 || excluded[0].TargetID != c1.TargetID() || !strings.Contains(excluded[0].Reason, "circuit open until") {
		t.Fatalf("during cooldown excluded=%+v", excluded)
	}

	// 5. After cooldown elapsed -> c1 enters half_open; probe failure re-opens circuit.
	t3 := t1.Add(301 * time.Second)
	probeFail := func(bin string, timeout time.Duration) error {
		return errors.New("connection refused")
	}
	healthy, excluded, modified := FilterCandidates(candidates, store, cbCfg, t3, lookAll, probeFail)
	if !modified {
		t.Fatal("expected store modified on probe failure")
	}
	if len(healthy) != 1 || len(excluded) != 1 || !strings.Contains(excluded[0].Reason, "probe failed") {
		t.Fatalf("probe fail: healthy=%+v excluded=%+v", healthy, excluded)
	}
	if store.Targets[c1.TargetID()].State != StateOpen {
		t.Fatalf("expected c1 re-opened after probe fail, got %+v", store.Targets[c1.TargetID()])
	}

	// 6. After next cooldown -> probe succeeds -> half_open eligible.
	t4 := t3.Add(301 * time.Second)
	probeOK := func(bin string, timeout time.Duration) error { return nil }
	healthy, excluded, modified = FilterCandidates(candidates, store, cbCfg, t4, lookAll, probeOK)
	if !modified {
		t.Fatal("expected store modified on half_open transition")
	}
	if len(healthy) != 2 || len(excluded) != 0 {
		t.Fatalf("half_open probe ok: healthy=%+v excluded=%+v", healthy, excluded)
	}
	if healthy[0].CircuitState != StateHalfOpen {
		t.Fatalf("expected c1 half_open, got %s", healthy[0].CircuitState)
	}

	// 7. Failure in half_open immediately re-opens circuit (even with threshold=2).
	t5 := t4.Add(5 * time.Second)
	store.RecordFailure(c1.TargetID(), "timeout", cbCfg.FailureThreshold, t5)
	if store.Targets[c1.TargetID()].State != StateOpen {
		t.Fatalf("expected half_open failure to re-open, got %+v", store.Targets[c1.TargetID()])
	}

	// 8. Success resets to closed.
	t6 := t5.Add(10 * time.Second)
	store.RecordSuccess(c1.TargetID(), t6)
	if st := store.Targets[c1.TargetID()]; st.State != StateClosed || st.ConsecutiveFailures != 0 || st.OpenedAt != "" || st.LastError != "" {
		t.Fatalf("after success: %+v", st)
	}
}

func TestFilterCandidatesMissingBinary(t *testing.T) {
	cbCfg := CircuitBreakerConfig{FailureThreshold: 2, CooldownSeconds: 300, ProbeTimeoutSeconds: 5}
	store := NewCircuitStore()
	candidates := []Candidate{
		{Harness: "codex", Model: "terra"},
		{Harness: "omp", Model: "glm53-flash"},
	}
	lookFn := func(bin string) (string, error) {
		if bin == "codex" {
			return "", errors.New("not found")
		}
		return "/usr/local/bin/" + bin, nil
	}

	healthy, excluded, _ := FilterCandidates(candidates, store, cbCfg, time.Now(), lookFn, nil)
	if len(healthy) != 1 || healthy[0].TargetID != "omp:glm53-flash" {
		t.Fatalf("unexpected healthy: %+v", healthy)
	}
	if len(excluded) != 1 || excluded[0].Reason != "binary not found" {
		t.Fatalf("unexpected excluded: %+v", excluded)
	}
}

func TestCircuitStorePersistenceIsolationAndReset(t *testing.T) {
	home := t.TempDir()
	now := time.Date(2026, 12, 3, 12, 0, 0, 0, time.UTC)

	store := NewCircuitStore()
	store.RecordFailure("codex:terra", "err1", 1, now)
	store.RecordFailure("omp:glm53-flash", "err2", 1, now)

	if err := SaveCircuitStore(home, "agy", store); err != nil {
		t.Fatalf("SaveCircuitStore failed: %v", err)
	}

	// agy loads its persisted state.
	loaded, err := LoadCircuitStore(home, "agy")
	if err != nil {
		t.Fatalf("LoadCircuitStore(agy) failed: %v", err)
	}
	if len(loaded.Targets) != 2 || loaded.Targets["codex:terra"].State != StateOpen {
		t.Fatalf("unexpected loaded store: %+v", loaded.Targets)
	}

	// claude store is isolated (empty).
	claudeStore, err := LoadCircuitStore(home, "claude")
	if err != nil {
		t.Fatalf("LoadCircuitStore(claude) failed: %v", err)
	}
	if len(claudeStore.Targets) != 0 {
		t.Fatalf("expected empty claude store, got %+v", claudeStore.Targets)
	}

	// Reset single target.
	loaded.Reset("codex:terra")
	if err := SaveCircuitStore(home, "agy", loaded); err != nil {
		t.Fatal(err)
	}
	loaded2, err := LoadCircuitStore(home, "agy")
	if err != nil {
		t.Fatal(err)
	}
	if len(loaded2.Targets) != 1 || loaded2.Targets["omp:glm53-flash"] == nil {
		t.Fatalf("after single reset: %+v", loaded2.Targets)
	}

	// Reset all targets.
	loaded2.Reset("")
	if err := SaveCircuitStore(home, "agy", loaded2); err != nil {
		t.Fatal(err)
	}
	loaded3, err := LoadCircuitStore(home, "agy")
	if err != nil {
		t.Fatal(err)
	}
	if len(loaded3.Targets) != 0 {
		t.Fatalf("after reset all: %+v", loaded3.Targets)
	}
}

func TestClassifyFailureDeterministicPatterns(t *testing.T) {
	cases := []struct {
		name    string
		errMsg  string
		output  string
		wantSig string
	}{
		{"model not found", `Model not found: gemini-99`, "", "deterministic:model_not_found"},
		{"unsupported model", `error: model "gpt-6" is not supported by this harness`, "", "deterministic:model_not_supported"},
		{"unknown model", `unknown model foo`, "", "deterministic:model_not_found"},
		{"invalid model", `Invalid model name "x/y"`, "", "deterministic:model_not_found"},
		{"model_not_found snake", `error code: model_not_found`, "", "deterministic:model_not_found"},
		{"denied_actions", ``, `{"status":"SUCCESS","response":"","denied_actions":[{"action":"command","display_name":"Bash"}]}`, "deterministic:permission_denied"},
		{"headless denial", `headless tool permission denied (denied_actions)`, "", "deterministic:permission_denied"},
		{"unknown flag", `error: unknown flag: --print-timeoutx`, "", "deterministic:cli_flag"},
		{"flag not defined", `flag provided but not defined: -foo`, "", "deterministic:cli_flag"},
		{"invalid argument", `invalid argument "abc" for "-x" flag`, "", "deterministic:cli_flag"},
		{"unexpected argument", `unexpected argument xyz`, "", "deterministic:cli_flag"},
		{"unauthorized", `HTTP 401 Unauthorized`, "", "deterministic:auth"},
		{"invalid api key", `invalid api key provided`, "", "deterministic:auth"},
		{"authentication failed", `authentication failed for provider`, "", "deterministic:auth"},
		{"401 code", `exit status 401`, `{"error":{"code":401}}`, "deterministic:auth"},
		{"403 forbidden", `403 Forbidden`, "", "deterministic:auth"},
		{"pattern in output only", `exit 1`, `Error: MODEL NOT FOUND for "terra"`, "deterministic:model_not_found"},
		{"case and whitespace normalized", "  MODEL\tNOT\tFOUND  ", "", "deterministic:model_not_found"},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			kind, sig := ClassifyFailure(tc.errMsg, tc.output)
			if kind != FailureKindDeterministic {
				t.Fatalf("kind = %q, want %q", kind, FailureKindDeterministic)
			}
			if tc.wantSig != "" && sig != tc.wantSig {
				t.Fatalf("signature = %q, want %q", sig, tc.wantSig)
			}
			if !strings.HasPrefix(sig, "deterministic:") {
				t.Fatalf("signature %q lacks deterministic: prefix", sig)
			}
		})
	}
}

func TestClassifyFailureTransient(t *testing.T) {
	cases := []struct {
		name    string
		errMsg  string
		output  string
		wantSig string
	}{
		{"timeout", `command timed out after 600s`, "", "transient:timeout"},
		{"rate limit", `HTTP 429 rate limit exceeded`, "", "transient:rate_limit"},
		{"generic exit 1", `exit status 1`, `some build failure output`, "transient:exit status 1"},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			kind, sig := ClassifyFailure(tc.errMsg, tc.output)
			if kind != FailureKindTransient {
				t.Fatalf("kind = %q, want %q", kind, FailureKindTransient)
			}
			if sig != tc.wantSig {
				t.Fatalf("signature = %q, want %q", sig, tc.wantSig)
			}
		})
	}
}

func TestRecordClassifiedFailureDeterministicTripsImmediately(t *testing.T) {
	now := time.Date(2026, 12, 5, 12, 0, 0, 0, time.UTC)
	store := NewCircuitStore()

	store.RecordClassifiedFailure("codex:terra", "model not found", FailureKindDeterministic, "deterministic:model_not_found", 3, now)

	st := store.Targets["codex:terra"]
	if st.State != StateOpen {
		t.Fatalf("state = %q, want open on first deterministic failure", st.State)
	}
	if st.ConsecutiveFailures != 1 {
		t.Fatalf("consecutive failures = %d, want 1", st.ConsecutiveFailures)
	}
	if st.LastErrorKind != FailureKindDeterministic || st.LastErrorSignature != "deterministic:model_not_found" {
		t.Fatalf("last error kind/signature = %q/%q", st.LastErrorKind, st.LastErrorSignature)
	}
	if st.LastError != "model not found" {
		t.Fatalf("last error = %q", st.LastError)
	}
}

func TestRecordClassifiedFailureSameSignatureTripsImmediately(t *testing.T) {
	now := time.Date(2026, 12, 5, 12, 0, 0, 0, time.UTC)
	store := NewCircuitStore()

	store.RecordClassifiedFailure("omp:glm53-flash", "boom alpha", FailureKindTransient, "transient:boom", 3, now)
	if st := store.Targets["omp:glm53-flash"]; st.State != StateClosed {
		t.Fatalf("after 1st distinct transient: state = %q, want closed", st.State)
	}

	store.RecordClassifiedFailure("omp:glm53-flash", "boom beta", FailureKindTransient, "transient:boom", 3, now)
	st := store.Targets["omp:glm53-flash"]
	if st.State != StateOpen {
		t.Fatalf("state = %q, want open on repeated identical signature (threshold 3)", st.State)
	}
	if st.ConsecutiveFailures != 2 {
		t.Fatalf("consecutive failures = %d, want 2", st.ConsecutiveFailures)
	}
	if st.LastErrorSignature != "transient:boom" {
		t.Fatalf("last error signature = %q", st.LastErrorSignature)
	}
}

func TestRecordClassifiedFailureDistinctSignaturesFollowThreshold(t *testing.T) {
	now := time.Date(2026, 12, 5, 12, 0, 0, 0, time.UTC)
	store := NewCircuitStore()

	// threshold 2: one distinct transient failure must NOT trip.
	store.RecordClassifiedFailure("omp:glm53-flash", "boom alpha", FailureKindTransient, "transient:boom_alpha", 2, now)
	if st := store.Targets["omp:glm53-flash"]; st.State != StateClosed {
		t.Fatalf("after 1st transient: state = %q, want closed", st.State)
	}

	// Different signature next: threshold rule applies, not the repeat rule.
	store.RecordClassifiedFailure("omp:glm53-flash", "boom beta", FailureKindTransient, "transient:boom_beta", 2, now)
	if st := store.Targets["omp:glm53-flash"]; st.State != StateOpen {
		t.Fatalf("after 2nd distinct transient: state = %q, want open via threshold", st.State)
	}

	// RecordSuccess clears kind/signature.
	store.RecordSuccess("omp:glm53-flash", now.Add(time.Minute))
	st := store.Targets["omp:glm53-flash"]
	if st.State != StateClosed || st.LastErrorKind != "" || st.LastErrorSignature != "" {
		t.Fatalf("after success: %+v, want closed with empty kind/signature", st)
	}
}

func TestRecordClassifiedFailureDistinctTransientsDoNotTripBelowThreshold(t *testing.T) {
	now := time.Date(2026, 12, 5, 12, 0, 0, 0, time.UTC)
	store := NewCircuitStore()

	// Two distinct transient signatures with threshold 3: no trip; the third
	// (also distinct) failure reaches threshold and trips.
	store.RecordClassifiedFailure("codex:terra", "boom alpha", FailureKindTransient, "transient:alpha", 3, now)
	store.RecordClassifiedFailure("codex:terra", "boom beta", FailureKindTransient, "transient:beta", 3, now)
	if st := store.Targets["codex:terra"]; st.State != StateClosed {
		t.Fatalf("after 2 distinct transients: state = %q, want closed", st.State)
	}

	store.RecordClassifiedFailure("codex:terra", "boom gamma", FailureKindTransient, "transient:gamma", 3, now)
	if st := store.Targets["codex:terra"]; st.State != StateOpen {
		t.Fatalf("after 3rd failure: state = %q, want open via threshold", st.State)
	}
}

func TestRecordFailureBackwardCompatible(t *testing.T) {
	now := time.Date(2026, 12, 5, 12, 0, 0, 0, time.UTC)
	store := NewCircuitStore()

	store.RecordFailure("codex:terra", "HTTP 503", 1, now)
	st := store.Targets["codex:terra"]
	if st.State != StateOpen || st.ConsecutiveFailures != 1 {
		t.Fatalf("legacy RecordFailure: %+v", st)
	}
	if st.LastErrorKind != FailureKindTransient || st.LastErrorSignature != "" {
		t.Fatalf("legacy RecordFailure kind/signature = %q/%q, want transient/empty", st.LastErrorKind, st.LastErrorSignature)
	}
}

func TestCircuitStoreRefusesSymlink(t *testing.T) {
	home := t.TempDir()
	realDir := t.TempDir()
	if err := os.Symlink(realDir, filepath.Join(home, ".codex")); err != nil {
		t.Fatal(err)
	}
	if err := SaveCircuitStore(home, "codex", NewCircuitStore()); !errors.Is(err, ErrSymlinkRefused) {
		t.Fatalf("expected ErrSymlinkRefused, got %v", err)
	}
}
