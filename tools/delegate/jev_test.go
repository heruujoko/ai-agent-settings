package main

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"sync/atomic"
	"testing"
)

func sampleHealthy() []HealthyCandidate {
	return []HealthyCandidate{
		{
			Candidate:    Candidate{Harness: "codex", Model: "terra", Description: "Primary implementer"},
			TargetID:     "codex:terra",
			CircuitState: StateClosed,
		},
		{
			Candidate:    Candidate{Harness: "omp", Model: "glm53-flash", Description: "Fast fallback"},
			TargetID:     "omp:glm53-flash",
			CircuitState: StateClosed,
		},
	}
}

func TestSelectTargetSingleFastPath(t *testing.T) {
	var hits atomic.Int32
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		hits.Add(1)
		w.WriteHeader(http.StatusInternalServerError)
	}))
	defer srv.Close()

	healthy := sampleHealthy()[:1]
	res := SelectTarget(context.Background(), "agy", "implementer", "add CLI", "/repo", healthy, map[string]string{
		"AGENT_STACK_ENDPOINT": srv.URL,
		"AGENT_STACK_API_KEY":  "secret",
	}, srv.Client())

	if hits.Load() != 0 {
		t.Fatalf("expected 0 HTTP calls for single candidate, got %d", hits.Load())
	}
	if res.Source != "single" || res.Selected.TargetID != "codex:terra" {
		t.Fatalf("unexpected single result: %+v", res)
	}
}

func TestSelectTargetHostedJevSuccess(t *testing.T) {
	var gotAuth string
	var gotBody map[string]any

	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		gotAuth = r.Header.Get("Authorization")
		if err := json.NewDecoder(r.Body).Decode(&gotBody); err != nil {
			t.Errorf("decode request: %v", err)
		}
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{
			"answers": {
				"target": {
					"type": "choice",
					"choice": "omp:glm53-flash",
					"confidence": 0.91
				}
			}
		}`))
	}))
	defer srv.Close()

	res := SelectTarget(context.Background(), "agy", "implementer", "quick bugfix", "/repo", sampleHealthy(), map[string]string{
		"AGENT_STACK_PROVIDER": "hosted",
		"AGENT_STACK_ENDPOINT": srv.URL,
		"AGENT_STACK_API_KEY":  "test-key",
	}, srv.Client())

	if gotAuth != "Bearer test-key" {
		t.Fatalf("Authorization = %q, want Bearer test-key", gotAuth)
	}
	if gotBody["model"] != DefaultJevHostedModel {
		t.Fatalf("model = %v, want %s", gotBody["model"], DefaultJevHostedModel)
	}
	if res.Source != "jev" || res.Selected.TargetID != "omp:glm53-flash" || res.Confidence != 0.91 {
		t.Fatalf("unexpected jev result: %+v", res)
	}
}

func TestSelectTargetCloudflareEnvelope(t *testing.T) {
	var gotBody map[string]any
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_ = json.NewDecoder(r.Body).Decode(&gotBody)
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{
			"success": true,
			"errors": [],
			"result": {
				"state": "Completed",
				"result": {
					"answers": {
						"target": {
							"type": "choice",
							"choice": "omp:glm53-flash",
							"confidence": 0.85
						}
					}
				}
			}
		}`))
	}))
	defer srv.Close()

	res := SelectTarget(context.Background(), "claude", "implementer", "refactor", "/repo", sampleHealthy(), map[string]string{
		"AGENT_STACK_PROVIDER":  "cloudflare",
		"AGENT_STACK_ENDPOINT":  srv.URL,
		"CLOUDFLARE_ACCOUNT_ID": "abc123",
		"CLOUDFLARE_API_TOKEN":  "cf-token",
	}, srv.Client())

	if gotBody["model"] != DefaultJevCloudflareModel {
		t.Fatalf("model = %v, want %s", gotBody["model"], DefaultJevCloudflareModel)
	}
	if _, hasInput := gotBody["input"]; !hasInput {
		t.Fatalf("expected cloudflare 'input' wrapper in request body: %+v", gotBody)
	}
	if res.Source != "jev" || res.Selected.TargetID != "omp:glm53-flash" {
		t.Fatalf("unexpected cloudflare result: %+v", res)
	}
}

func TestSelectTargetFallbacks(t *testing.T) {
	t.Run("missing API key", func(t *testing.T) {
		res := SelectTarget(context.Background(), "agy", "implementer", "task", "/repo", sampleHealthy(), map[string]string{}, nil)
		if res.Source != "fallback" || res.Selected.TargetID != "codex:terra" {
			t.Fatalf("unexpected fallback: %+v", res)
		}
	})

	t.Run("low confidence", func(t *testing.T) {
		srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			_, _ = w.Write([]byte(`{"answers":{"target":{"type":"choice","choice":"omp:glm53-flash","confidence":0.2}}}`))
		}))
		defer srv.Close()

		res := SelectTarget(context.Background(), "agy", "implementer", "task", "/repo", sampleHealthy(), map[string]string{
			"AGENT_STACK_ENDPOINT":       srv.URL,
			"AGENT_STACK_API_KEY":        "k",
			"AGENT_STACK_MIN_CONFIDENCE": "0.5",
		}, srv.Client())
		if res.Source != "fallback" || res.Selected.TargetID != "codex:terra" {
			t.Fatalf("expected fallback on low confidence, got %+v", res)
		}
	})

	t.Run("unknown choice", func(t *testing.T) {
		srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			_, _ = w.Write([]byte(`{"answers":{"target":{"type":"choice","choice":"claude:opus","confidence":0.99}}}`))
		}))
		defer srv.Close()

		res := SelectTarget(context.Background(), "agy", "implementer", "task", "/repo", sampleHealthy(), map[string]string{
			"AGENT_STACK_ENDPOINT": srv.URL,
			"AGENT_STACK_API_KEY":  "k",
		}, srv.Client())
		if res.Source != "fallback" || res.Selected.TargetID != "codex:terra" {
			t.Fatalf("expected fallback on unknown choice, got %+v", res)
		}
	})

	t.Run("HTTP 500", func(t *testing.T) {
		srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			w.WriteHeader(http.StatusInternalServerError)
		}))
		defer srv.Close()

		res := SelectTarget(context.Background(), "agy", "implementer", "task", "/repo", sampleHealthy(), map[string]string{
			"AGENT_STACK_ENDPOINT": srv.URL,
			"AGENT_STACK_API_KEY":  "k",
		}, srv.Client())
		if res.Source != "fallback" || res.Selected.TargetID != "codex:terra" {
			t.Fatalf("expected fallback on HTTP 500, got %+v", res)
		}
	})

	t.Run("cloudflare incomplete envelope", func(t *testing.T) {
		srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			_, _ = w.Write([]byte(`{"success":true,"errors":[],"result":{"state":"Pending"}}`))
		}))
		defer srv.Close()

		res := SelectTarget(context.Background(), "agy", "implementer", "task", "/repo", sampleHealthy(), map[string]string{
			"AGENT_STACK_PROVIDER":  "cloudflare",
			"AGENT_STACK_ENDPOINT":  srv.URL,
			"CLOUDFLARE_ACCOUNT_ID": "abc123",
			"CLOUDFLARE_API_TOKEN":  "cf-token",
		}, srv.Client())
		if res.Source != "fallback" || res.Selected.TargetID != "codex:terra" {
			t.Fatalf("expected fallback on incomplete CF envelope, got %+v", res)
		}
	})
}
