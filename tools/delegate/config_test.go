package main

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestStoreDirAndPerOrchestratorIsolation(t *testing.T) {
	home := t.TempDir()

	expectedDirs := map[string]string{
		"agy":    filepath.Join(home, ".gemini", "agent-stack"),
		"claude": filepath.Join(home, ".claude", "agent-stack"),
		"codex":  filepath.Join(home, ".codex", "agent-stack"),
		"omp":    filepath.Join(home, ".omp", "agent-stack"),
	}

	for orch, wantDir := range expectedDirs {
		got, err := StoreDir(home, orch)
		if err != nil {
			t.Fatalf("StoreDir(%q) unexpected error: %v", orch, err)
		}
		if got != wantDir {
			t.Fatalf("StoreDir(%q) = %q, want %q", orch, got, wantDir)
		}
	}

	// Write delegation.json ONLY for codex.
	codexDir := expectedDirs["codex"]
	if err := os.MkdirAll(codexDir, 0o700); err != nil {
		t.Fatal(err)
	}
	codexCfg := `{"roles":{"implementer":[{"harness":"agy","model":"neon"}]}}`
	if err := os.WriteFile(filepath.Join(codexDir, "delegation.json"), []byte(codexCfg), 0o600); err != nil {
		t.Fatal(err)
	}

	// codex loads its own config.
	cfg, _, err := LoadConfig(home, "codex", map[string]string{})
	if err != nil {
		t.Fatalf("LoadConfig(codex) error: %v", err)
	}
	if len(cfg.Roles["implementer"]) != 1 || cfg.Roles["implementer"][0].TargetID() != "agy:neon" {
		t.Fatalf("unexpected codex config: %+v", cfg)
	}

	// Other orchestrators MUST NOT read codex's config.
	for _, other := range []string{"agy", "claude", "omp"} {
		otherCfg, _, err := LoadConfig(home, other, map[string]string{})
		if !errors.Is(err, ErrNotConfigured) {
			t.Fatalf("LoadConfig(%q) err = %v, want ErrNotConfigured", other, err)
		}
		if otherCfg != nil {
			t.Fatalf("LoadConfig(%q) returned non-nil config", other)
		}
	}
}

func TestConfigOverrideEnvVar(t *testing.T) {
	home := t.TempDir()
	customPath := filepath.Join(t.TempDir(), "custom-delegation.json")
	content := `{"roles":{"reviewer":[{"harness":"agy","model":"carbon","mode":"plan"}]}}`
	if err := os.WriteFile(customPath, []byte(content), 0o600); err != nil {
		t.Fatal(err)
	}

	cfg, gotPath, err := LoadConfig(home, "claude", map[string]string{
		"AGENT_STACK_DELEGATION_CONFIG": customPath,
	})
	if err != nil {
		t.Fatalf("LoadConfig with override failed: %v", err)
	}
	if gotPath != customPath {
		t.Fatalf("gotPath = %q, want %q", gotPath, customPath)
	}
	if cfg.CircuitBreaker.FailureThreshold != DefaultFailureThreshold ||
		cfg.CircuitBreaker.CooldownSeconds != DefaultCooldownSeconds ||
		cfg.CircuitBreaker.ProbeTimeoutSeconds != DefaultProbeTimeoutSeconds {
		t.Fatalf("defaults not applied: %+v", cfg.CircuitBreaker)
	}
}

func TestSymlinkRefusal(t *testing.T) {
	// 1. Symlink at <home>/.gemini
	t.Run("harness dir symlink", func(t *testing.T) {
		home := t.TempDir()
		realDir := t.TempDir()
		if err := os.Symlink(realDir, filepath.Join(home, ".gemini")); err != nil {
			t.Fatal(err)
		}
		if _, err := StoreDir(home, "agy"); !errors.Is(err, ErrSymlinkRefused) {
			t.Fatalf("expected ErrSymlinkRefused, got %v", err)
		}
	})

	// 2. Symlink at <home>/.claude/agent-stack
	t.Run("agent-stack dir symlink", func(t *testing.T) {
		home := t.TempDir()
		realDir := t.TempDir()
		if err := os.MkdirAll(filepath.Join(home, ".claude"), 0o700); err != nil {
			t.Fatal(err)
		}
		if err := os.Symlink(realDir, filepath.Join(home, ".claude", "agent-stack")); err != nil {
			t.Fatal(err)
		}
		if _, err := StoreDir(home, "claude"); !errors.Is(err, ErrSymlinkRefused) {
			t.Fatalf("expected ErrSymlinkRefused, got %v", err)
		}
	})

	// 3. Symlink at delegation.json
	t.Run("delegation.json symlink", func(t *testing.T) {
		home := t.TempDir()
		realFile := filepath.Join(t.TempDir(), "real.json")
		if err := os.WriteFile(realFile, []byte(`{"roles":{}}`), 0o600); err != nil {
			t.Fatal(err)
		}
		dir := filepath.Join(home, ".omp", "agent-stack")
		if err := os.MkdirAll(dir, 0o700); err != nil {
			t.Fatal(err)
		}
		if err := os.Symlink(realFile, filepath.Join(dir, "delegation.json")); err != nil {
			t.Fatal(err)
		}
		if _, _, err := LoadConfig(home, "omp", map[string]string{}); !errors.Is(err, ErrSymlinkRefused) {
			t.Fatalf("expected ErrSymlinkRefused, got %v", err)
		}
	})
}

func TestSkipPermissionsValidation(t *testing.T) {
	t.Run("agy candidate accepts skip_permissions", func(t *testing.T) {
		data := []byte(`{"roles":{"implementer":[{"harness":"agy","model":"neon","skip_permissions":true}]}}`)
		cfg, err := ParseConfig(data)
		if err != nil {
			t.Fatalf("ParseConfig(agy skip_permissions) error: %v", err)
		}
		c := cfg.Roles["implementer"][0]
		if !c.SkipPermissions {
			t.Fatal("SkipPermissions = false, want true")
		}
	})

	t.Run("non-agy candidate rejects skip_permissions", func(t *testing.T) {
		for _, harness := range []string{"codex", "claude", "omp"} {
			data := fmt.Sprintf(`{"roles":{"implementer":[{"harness":%q,"model":"m","skip_permissions":true}]}}`, harness)
			_, err := ParseConfig([]byte(data))
			if err == nil {
				t.Fatalf("harness %q: expected skip_permissions rejection, got nil", harness)
			}
			if !strings.Contains(err.Error(), "skip_permissions is only supported for harness") {
				t.Fatalf("harness %q: unexpected error: %v", harness, err)
			}
		}
	})
}

func TestConfigValidationErrors(t *testing.T) {
	cases := []struct {
		name string
		raw  string
	}{
		{"invalid harness", `{"roles":{"implementer":[{"harness":"vim","model":"x"}]}}`},
		{"empty model", `{"roles":{"implementer":[{"harness":"codex","model":"   "}]}}`},
		{"invalid agy mode", `{"roles":{"reviewer":[{"harness":"agy","model":"carbon","mode":"yolo"}]}}`},
		{"invalid codex sandbox", `{"roles":{"implementer":[{"harness":"codex","model":"terra","sandbox":"root"}]}}`},
		{"invalid claude permission_mode", `{"roles":{"implementer":[{"harness":"claude","model":"sonnet","permission_mode":"bypass"}]}}`},
		{"zero failure threshold", `{"circuit_breaker":{"failure_threshold":0},"roles":{}}`},
		{"negative cooldown", `{"circuit_breaker":{"cooldown_seconds":-10},"roles":{}}`},
		{"zero probe timeout", `{"circuit_breaker":{"probe_timeout_seconds":0},"roles":{}}`},
	}

	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			if _, err := ParseConfig([]byte(tc.raw)); err == nil {
				t.Fatalf("ParseConfig(%s) expected error, got nil", tc.name)
			}
		})
	}
}

func TestExampleConfigParses(t *testing.T) {
	data, err := os.ReadFile("delegation.example.json")
	if err != nil {
		t.Fatalf("read delegation.example.json: %v", err)
	}
	cfg, err := ParseConfig(data)
	if err != nil {
		t.Fatalf("ParseConfig(delegation.example.json): %v", err)
	}
	for _, role := range []string{"planner", "implementer", "reviewer", "ops"} {
		if len(cfg.Roles[role]) == 0 {
			t.Fatalf("example config missing role %q", role)
		}
	}
	for range cfg.Roles["planner"] {
		if !isReadOnlyRole("planner") {
			t.Fatal("planner expected to be read-only role")
		}
	}
	for range cfg.Roles["implementer"] {
		if isReadOnlyRole("implementer") {
			t.Fatal("implementer must not be a read-only role")
		}
	}
}
