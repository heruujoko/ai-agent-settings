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
