package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
)

const (
	DefaultFailureThreshold    = 2
	DefaultCooldownSeconds     = 300
	DefaultProbeTimeoutSeconds = 5
)

var (
	ErrNotConfigured  = errors.New("delegation config not found")
	ErrSymlinkRefused = errors.New("refusing to use symlink")
)

// HarnessDirs maps each supported harness name to its home dot-directory.
var HarnessDirs = map[string]string{
	"agy":    ".gemini",
	"claude": ".claude",
	"codex":  ".codex",
	"omp":    ".omp",
}

var (
	allowedAgyModes = map[string]bool{
		"plan":         true,
		"accept-edits": true,
		"auto":         true,
	}
	allowedCodexSandboxes = map[string]bool{
		"read-only":       true,
		"workspace-write": true,
	}
	allowedClaudePermModes = map[string]bool{
		"plan":        true,
		"acceptEdits": true,
		"default":     true,
	}
)

type CircuitBreakerConfig struct {
	FailureThreshold    int `json:"failure_threshold"`
	CooldownSeconds     int `json:"cooldown_seconds"`
	ProbeTimeoutSeconds int `json:"probe_timeout_seconds"`
}

type Candidate struct {
	Harness         string `json:"harness"`
	Model           string `json:"model"`
	ReasoningEffort string `json:"reasoning_effort,omitempty"`
	Mode            string `json:"mode,omitempty"`
	Sandbox         string `json:"sandbox,omitempty"`
	PermissionMode  string `json:"permission_mode,omitempty"`
	SkipPermissions bool   `json:"skip_permissions,omitempty"`
	Description     string `json:"description,omitempty"`
}

func (c Candidate) TargetID() string {
	return c.Harness + ":" + c.Model
}

type DelegationConfig struct {
	CircuitBreaker CircuitBreakerConfig   `json:"circuit_breaker"`
	Roles          map[string][]Candidate `json:"roles"`
}

type rawCircuitBreakerConfig struct {
	FailureThreshold    *int `json:"failure_threshold"`
	CooldownSeconds     *int `json:"cooldown_seconds"`
	ProbeTimeoutSeconds *int `json:"probe_timeout_seconds"`
}

type rawDelegationConfig struct {
	CircuitBreaker *rawCircuitBreakerConfig `json:"circuit_breaker"`
	Roles          map[string][]Candidate   `json:"roles"`
}

// ValidateHarness returns an error if harness is not one of agy, claude, codex, omp.
func ValidateHarness(harness string) error {
	if _, ok := HarnessDirs[harness]; !ok {
		return fmt.Errorf("unsupported harness %q (supported: agy, claude, codex, omp)", harness)
	}
	return nil
}

// resolveHome returns home if non-empty, otherwise os.UserHomeDir().
func resolveHome(home string) (string, error) {
	if strings.TrimSpace(home) != "" {
		return home, nil
	}
	h, err := os.UserHomeDir()
	if err != nil {
		return "", fmt.Errorf("cannot determine home directory: %w", err)
	}
	return h, nil
}

func checkNotSymlink(path string) error {
	info, err := os.Lstat(path)
	if err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return nil
		}
		return err
	}
	if info.Mode()&os.ModeSymlink != 0 {
		return fmt.Errorf("%w: %s", ErrSymlinkRefused, path)
	}
	return nil
}

// StoreDir returns <home>/.<harness-dir>/agent-stack and refuses symlinks at
// <home>/.<harness-dir> or <home>/.<harness-dir>/agent-stack.
func StoreDir(home, orchestrator string) (string, error) {
	if err := ValidateHarness(orchestrator); err != nil {
		return "", err
	}
	resolvedHome, err := resolveHome(home)
	if err != nil {
		return "", err
	}
	hdir := HarnessDirs[orchestrator]
	parent := filepath.Join(resolvedHome, hdir)
	if err := checkNotSymlink(parent); err != nil {
		return "", err
	}
	store := filepath.Join(parent, "agent-stack")
	if err := checkNotSymlink(store); err != nil {
		return "", err
	}
	return store, nil
}

// ConfigPath returns AGENT_STACK_DELEGATION_CONFIG if set, otherwise
// <StoreDir(home, orchestrator)>/delegation.json.
func ConfigPath(home, orchestrator string, env map[string]string) (string, error) {
	if err := ValidateHarness(orchestrator); err != nil {
		return "", err
	}
	if override := strings.TrimSpace(env["AGENT_STACK_DELEGATION_CONFIG"]); override != "" {
		if err := checkNotSymlink(override); err != nil {
			return "", err
		}
		return override, nil
	}
	store, err := StoreDir(home, orchestrator)
	if err != nil {
		return "", err
	}
	cfgPath := filepath.Join(store, "delegation.json")
	if err := checkNotSymlink(cfgPath); err != nil {
		return "", err
	}
	return cfgPath, nil
}

// LoadConfig loads and validates the orchestrator's delegation.json.
// If the config file does not exist, it returns (nil, path, ErrNotConfigured).
func LoadConfig(home, orchestrator string, env map[string]string) (*DelegationConfig, string, error) {
	cfgPath, err := ConfigPath(home, orchestrator, env)
	if err != nil {
		return nil, "", err
	}
	data, err := os.ReadFile(cfgPath)
	if err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return nil, cfgPath, ErrNotConfigured
		}
		return nil, cfgPath, fmt.Errorf("read config %s: %w", cfgPath, err)
	}
	cfg, err := ParseConfig(data)
	if err != nil {
		return nil, cfgPath, fmt.Errorf("invalid config %s: %w", cfgPath, err)
	}
	return cfg, cfgPath, nil
}

// ParseConfig unmarshals, applies defaults, and validates a DelegationConfig JSON payload.
func ParseConfig(data []byte) (*DelegationConfig, error) {
	var raw rawDelegationConfig
	if err := json.Unmarshal(data, &raw); err != nil {
		return nil, fmt.Errorf("parse JSON: %w", err)
	}

	cb := CircuitBreakerConfig{
		FailureThreshold:    DefaultFailureThreshold,
		CooldownSeconds:     DefaultCooldownSeconds,
		ProbeTimeoutSeconds: DefaultProbeTimeoutSeconds,
	}
	if raw.CircuitBreaker != nil {
		if raw.CircuitBreaker.FailureThreshold != nil {
			cb.FailureThreshold = *raw.CircuitBreaker.FailureThreshold
		}
		if raw.CircuitBreaker.CooldownSeconds != nil {
			cb.CooldownSeconds = *raw.CircuitBreaker.CooldownSeconds
		}
		if raw.CircuitBreaker.ProbeTimeoutSeconds != nil {
			cb.ProbeTimeoutSeconds = *raw.CircuitBreaker.ProbeTimeoutSeconds
		}
	}

	if cb.FailureThreshold <= 0 {
		return nil, fmt.Errorf("circuit_breaker.failure_threshold must be positive, got %d", cb.FailureThreshold)
	}
	if cb.CooldownSeconds <= 0 {
		return nil, fmt.Errorf("circuit_breaker.cooldown_seconds must be positive, got %d", cb.CooldownSeconds)
	}
	if cb.ProbeTimeoutSeconds <= 0 {
		return nil, fmt.Errorf("circuit_breaker.probe_timeout_seconds must be positive, got %d", cb.ProbeTimeoutSeconds)
	}

	roles := raw.Roles
	if roles == nil {
		roles = map[string][]Candidate{}
	}
	for role, candidates := range roles {
		if strings.TrimSpace(role) == "" {
			return nil, errors.New("role name must not be empty")
		}
		for i, c := range candidates {
			if err := ValidateCandidate(c); err != nil {
				return nil, fmt.Errorf("role %q candidate[%d]: %w", role, i, err)
			}
		}
	}

	return &DelegationConfig{
		CircuitBreaker: cb,
		Roles:          roles,
	}, nil
}

// ValidateCandidate validates a single candidate definition.
func ValidateCandidate(c Candidate) error {
	if err := ValidateHarness(c.Harness); err != nil {
		return err
	}
	if strings.TrimSpace(c.Model) == "" {
		return errors.New("model must not be empty")
	}
	if c.ReasoningEffort != "" {
		if c.Harness != "codex" {
			return errors.New("reasoning_effort is only supported for harness \"codex\"")
		}
		switch c.ReasoningEffort {
		case "low", "medium", "high", "xhigh", "max", "ultra":
		default:
			return fmt.Errorf("invalid reasoning_effort %q", c.ReasoningEffort)
		}
	}
	if c.Mode != "" && !allowedAgyModes[c.Mode] {
		return fmt.Errorf("invalid mode %q (allowed: plan, accept-edits, auto)", c.Mode)
	}
	if c.Sandbox != "" && !allowedCodexSandboxes[c.Sandbox] {
		return fmt.Errorf("invalid sandbox %q (allowed: read-only, workspace-write)", c.Sandbox)
	}
	if c.PermissionMode != "" && !allowedClaudePermModes[c.PermissionMode] {
		return fmt.Errorf("invalid permission_mode %q (allowed: plan, acceptEdits, default)", c.PermissionMode)
	}
	if c.SkipPermissions && c.Harness != "agy" {
		return fmt.Errorf("skip_permissions is only supported for harness \"agy\"")
	}
	return nil
}

// EnvironMap converts os.Environ() into a map[string]string.
func EnvironMap() map[string]string {
	env := make(map[string]string)
	for _, kv := range os.Environ() {
		if k, v, ok := strings.Cut(kv, "="); ok {
			env[k] = v
		}
	}
	return env
}
