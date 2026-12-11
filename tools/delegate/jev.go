package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"net/http"
	"strconv"
	"strings"
	"time"
)

const (
	DefaultJevEndpoint        = "https://jevtypesafeai.com/api/v1/decide"
	DefaultJevHostedModel     = "jev-latest"
	DefaultJevCloudflareModel = "typesafe/jev"
	DefaultJevTimeoutSec      = 10
	DefaultJevMinConfidence   = 0.5
)

type JevConfig struct {
	Provider      string
	Endpoint      string
	APIKey        string
	Model         string
	Timeout       time.Duration
	MinConfidence float64
}

type SelectResult struct {
	Selected   HealthyCandidate `json:"selected"`
	Source     string           `json:"source"` // "single" | "jev" | "fallback"
	Reason     string           `json:"reason"`
	Confidence float64          `json:"confidence,omitempty"`
}

func getEnv(env map[string]string, key, def string) string {
	if v, ok := env[key]; ok {
		return v
	}
	return def
}

func isAlphaNum(s string) bool {
	if s == "" {
		return false
	}
	for _, r := range s {
		if !((r >= 'a' && r <= 'z') || (r >= 'A' && r <= 'Z') || (r >= '0' && r <= '9')) {
			return false
		}
	}
	return true
}

// LoadJevConfig parses AGENT_STACK_* and CLOUDFLARE_* env vars matching adjudicator.py.
func LoadJevConfig(env map[string]string) (*JevConfig, error) {
	provider := strings.TrimSpace(getEnv(env, "AGENT_STACK_PROVIDER", "hosted"))
	if provider == "" {
		provider = "hosted"
	}
	if provider != "hosted" && provider != "cloudflare" {
		return nil, fmt.Errorf("invalid AGENT_STACK_PROVIDER %q", provider)
	}

	timeoutStr := strings.TrimSpace(getEnv(env, "AGENT_STACK_TIMEOUT", strconv.Itoa(DefaultJevTimeoutSec)))
	timeoutSec, err := strconv.Atoi(timeoutStr)
	if err != nil || timeoutSec <= 0 {
		return nil, fmt.Errorf("invalid AGENT_STACK_TIMEOUT %q", timeoutStr)
	}

	minConfStr := strings.TrimSpace(getEnv(env, "AGENT_STACK_MIN_CONFIDENCE", strconv.FormatFloat(DefaultJevMinConfidence, 'f', -1, 64)))
	minConf, err := strconv.ParseFloat(minConfStr, 64)
	if err != nil || math.IsNaN(minConf) || math.IsInf(minConf, 0) || minConf < 0 || minConf > 1 {
		return nil, fmt.Errorf("invalid AGENT_STACK_MIN_CONFIDENCE %q", minConfStr)
	}

	defaultModel := DefaultJevHostedModel
	if provider == "cloudflare" {
		defaultModel = DefaultJevCloudflareModel
	}
	model := strings.TrimSpace(getEnv(env, "AGENT_STACK_MODEL", defaultModel))
	if model == "" {
		model = defaultModel
	}

	cfg := &JevConfig{
		Provider:      provider,
		Model:         model,
		Timeout:       time.Duration(timeoutSec) * time.Second,
		MinConfidence: minConf,
	}

	if provider == "cloudflare" {
		endpointOverride := strings.TrimSpace(env["AGENT_STACK_ENDPOINT"])
		if endpointOverride != "" {
			cfg.Endpoint = endpointOverride
		} else {
			accountID := strings.TrimSpace(env["CLOUDFLARE_ACCOUNT_ID"])
			if !isAlphaNum(accountID) {
				return nil, errors.New("invalid CLOUDFLARE_ACCOUNT_ID")
			}
			cfg.Endpoint = fmt.Sprintf("https://api.cloudflare.com/client/v4/accounts/%s/ai/run", accountID)
		}
		cfg.APIKey = strings.TrimSpace(env["CLOUDFLARE_API_TOKEN"])
	} else {
		endpoint := strings.TrimSpace(env["AGENT_STACK_ENDPOINT"])
		if endpoint == "" {
			endpoint = strings.TrimSpace(env["AGENT_STACK_API_URL"])
		}
		if endpoint == "" {
			endpoint = strings.TrimSpace(env["AGENT_STACK_JEV_URL"])
		}
		if endpoint == "" {
			endpoint = DefaultJevEndpoint
		}
		cfg.Endpoint = endpoint
		apiKey := strings.TrimSpace(env["AGENT_STACK_API_KEY"])
		if apiKey == "" {
			apiKey = strings.TrimSpace(env["JEV_API_KEY"])
		}
		cfg.APIKey = apiKey
	}

	return cfg, nil
}

type jevCandidateState struct {
	ID           string `json:"id"`
	Harness      string `json:"harness"`
	Model        string `json:"model"`
	Description  string `json:"description,omitempty"`
	CircuitState string `json:"circuit_state"`
}

type jevAnswer struct {
	Type       string   `json:"type"`
	Choice     string   `json:"choice"`
	Confidence *float64 `json:"confidence"`
}

func buildJevRequestBody(orchestrator, role, task, cwd string, healthy []HealthyCandidate, cfg *JevConfig) ([]byte, error) {
	candidatesState := make([]jevCandidateState, 0, len(healthy))
	criteria := make(map[string]string, len(healthy))

	for _, h := range healthy {
		candidatesState = append(candidatesState, jevCandidateState{
			ID:           h.TargetID,
			Harness:      h.Candidate.Harness,
			Model:        h.Candidate.Model,
			Description:  h.Candidate.Description,
			CircuitState: h.CircuitState,
		})
		desc := strings.TrimSpace(h.Candidate.Description)
		if desc == "" {
			desc = fmt.Sprintf("Use %s harness with model %s", h.Candidate.Harness, h.Candidate.Model)
		} else {
			desc = fmt.Sprintf("%s (harness=%s, model=%s)", desc, h.Candidate.Harness, h.Candidate.Model)
		}
		criteria[h.TargetID] = desc
	}

	core := map[string]any{
		"state": map[string]any{
			"orchestrator": orchestrator,
			"role":         role,
			"task":         task,
			"cwd":          cwd,
			"candidates":   candidatesState,
		},
		"questions": map[string]any{
			"target": map[string]any{
				"type":         "choice",
				"instructions": "Select the best healthy harness:model target for this delegation role and task. Compare the task against each candidate: judge its complexity, scope, and speed-versus-depth needs, then weigh the candidate's description and circuit_state (prefer closed over half_open). Match lightweight, boilerplate, or fast tasks to fast/lightweight candidates; match multi-file, complex, or high-risk tasks to primary/high-effort candidates. Candidates are listed in the user's configured priority order (first = highest priority); when candidates are otherwise comparable in task fit and circuit_state, prefer the earlier candidate.",
				"criteria":     criteria,
			},
		},
	}

	var payload map[string]any
	if cfg.Provider == "cloudflare" {
		payload = map[string]any{
			"model": cfg.Model,
			"input": core,
		}
	} else {
		payload = map[string]any{
			"model":     cfg.Model,
			"state":     core["state"],
			"questions": core["questions"],
		}
	}

	return json.Marshal(payload)
}

func extractJevTargetAnswer(body []byte, provider string) (*jevAnswer, error) {
	if provider == "cloudflare" {
		var env struct {
			Success *bool             `json:"success"`
			Errors  []json.RawMessage `json:"errors"`
			Result  *struct {
				State  string `json:"state"`
				Result *struct {
					Answers map[string]jevAnswer `json:"answers"`
				} `json:"result"`
			} `json:"result"`
		}
		if err := json.Unmarshal(body, &env); err != nil {
			return nil, fmt.Errorf("invalid Cloudflare JSON: %w", err)
		}
		if env.Success == nil || !*env.Success || env.Errors == nil || len(env.Errors) != 0 {
			return nil, errors.New("Cloudflare envelope reported failure or errors")
		}
		if env.Result == nil || env.Result.State != "Completed" || env.Result.Result == nil {
			return nil, errors.New("Cloudflare response did not complete successfully")
		}
		ans, ok := env.Result.Result.Answers["target"]
		if !ok {
			return nil, errors.New("missing answers.target in Cloudflare response")
		}
		return &ans, nil
	}

	var resp struct {
		Answers map[string]jevAnswer `json:"answers"`
	}
	if err := json.Unmarshal(body, &resp); err != nil {
		return nil, fmt.Errorf("invalid jev JSON: %w", err)
	}
	ans, ok := resp.Answers["target"]
	if !ok {
		return nil, errors.New("missing answers.target in jev response")
	}
	return &ans, nil
}

// SelectTarget chooses the best candidate from healthy.
// - 1 healthy candidate -> immediate "single" selection with no HTTP call.
// - >=2 healthy candidates -> calls jev; falls back deterministically to healthy[0] on any error/low confidence.
func SelectTarget(
	ctx context.Context,
	orchestrator, role, task, cwd string,
	healthy []HealthyCandidate,
	env map[string]string,
	httpClient *http.Client,
) SelectResult {
	if len(healthy) == 0 {
		return SelectResult{
			Source: "none",
			Reason: "no healthy candidates",
		}
	}
	if len(healthy) == 1 {
		return SelectResult{
			Selected: healthy[0],
			Source:   "single",
			Reason:   "single healthy candidate",
		}
	}

	fallback := func(reason string) SelectResult {
		return SelectResult{
			Selected: healthy[0],
			Source:   "fallback",
			Reason:   reason,
		}
	}

	cfg, err := LoadJevConfig(env)
	if err != nil {
		return fallback(fmt.Sprintf("jev config error: %v", err))
	}
	if cfg.APIKey == "" {
		return fallback("provider API key not set")
	}

	reqBody, err := buildJevRequestBody(orchestrator, role, task, cwd, healthy, cfg)
	if err != nil {
		return fallback(fmt.Sprintf("failed to build jev request: %v", err))
	}

	reqCtx, cancel := context.WithTimeout(ctx, cfg.Timeout)
	defer cancel()

	req, err := http.NewRequestWithContext(reqCtx, http.MethodPost, cfg.Endpoint, bytes.NewReader(reqBody))
	if err != nil {
		return fallback(fmt.Sprintf("failed to create jev request: %v", err))
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Authorization", "Bearer "+cfg.APIKey)

	client := httpClient
	if client == nil {
		client = &http.Client{Timeout: cfg.Timeout}
	}

	resp, err := client.Do(req)
	if err != nil {
		return fallback(fmt.Sprintf("jev request failed: %v", err))
	}
	defer resp.Body.Close()

	respBytes, err := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	if err != nil {
		return fallback(fmt.Sprintf("failed to read jev response: %v", err))
	}
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return fallback(fmt.Sprintf("jev HTTP %d", resp.StatusCode))
	}

	ans, err := extractJevTargetAnswer(respBytes, cfg.Provider)
	if err != nil {
		return fallback(err.Error())
	}
	if ans.Type != "choice" {
		return fallback(fmt.Sprintf("unexpected jev answer type %q", ans.Type))
	}
	if ans.Confidence == nil || math.IsNaN(*ans.Confidence) || math.IsInf(*ans.Confidence, 0) || *ans.Confidence < 0 || *ans.Confidence > 1 {
		return fallback("missing or invalid jev confidence")
	}
	conf := *ans.Confidence
	if conf < cfg.MinConfidence {
		return fallback(fmt.Sprintf("jev confidence %.2f below threshold %.2f", conf, cfg.MinConfidence))
	}

	for _, h := range healthy {
		if h.TargetID == ans.Choice {
			return SelectResult{
				Selected:   h,
				Source:     "jev",
				Reason:     fmt.Sprintf("jev selected %s (confidence %.2f)", h.TargetID, conf),
				Confidence: conf,
			}
		}
	}

	return fallback(fmt.Sprintf("jev returned unknown candidate %q", ans.Choice))
}
