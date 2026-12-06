package main

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"os/exec"
	"sort"
	"strings"
	"time"
)

type RouteOutput struct {
	Orchestrator      string              `json:"orchestrator,omitempty"`
	Role              string              `json:"role,omitempty"`
	Status            string              `json:"status"` // "ok" | "unconfigured" | "unavailable"
	Selected          *Candidate          `json:"selected,omitempty"`
	TargetID          string              `json:"target_id,omitempty"`
	Source            string              `json:"source"`
	Reason            string              `json:"reason,omitempty"`
	Confidence        float64             `json:"confidence,omitempty"`
	HealthyCandidates []HealthyCandidate  `json:"healthy_candidates,omitempty"`
	Excluded          []ExcludedCandidate `json:"excluded,omitempty"`
}

type StatusCandidateInfo struct {
	TargetID     string       `json:"target_id"`
	Candidate    Candidate    `json:"candidate"`
	BinaryFound  bool         `json:"binary_found"`
	CircuitState string       `json:"circuit_state"`
	Details      *TargetState `json:"details,omitempty"`
}

type StatusOutput struct {
	Orchestrator       string                           `json:"orchestrator"`
	ConfigPath         string                           `json:"config_path"`
	Configured         bool                             `json:"configured"`
	CircuitBreakerPath string                           `json:"circuit_breaker_path"`
	CircuitBreaker     *CircuitBreakerConfig            `json:"circuit_breaker,omitempty"`
	Roles              map[string][]StatusCandidateInfo `json:"roles,omitempty"`
	TrackedTargets     map[string]*TargetState          `json:"tracked_targets,omitempty"`
}

type ResetOutput struct {
	Orchestrator       string `json:"orchestrator"`
	Target             string `json:"target"`
	CircuitBreakerPath string `json:"circuit_breaker_path"`
	Status             string `json:"status"`
}

func printJSON(w io.Writer, v any) {
	enc := json.NewEncoder(w)
	enc.SetIndent("", "  ")
	_ = enc.Encode(v)
}

func printUsage(w io.Writer) {
	fmt.Fprintln(w, `agent-stack-delegate: cross-harness delegation router & runner

Usage:
  agent-stack-delegate route  --orchestrator <agy|claude|codex|omp> --role <role> [--task <summary>] [--cwd <dir>] [--home <dir>] [--probe]
  agent-stack-delegate run    --orchestrator <agy|claude|codex|omp> --role <role> --handoff <path> [--selection <route-json>] [--task <summary>] [--cwd <dir>] [--timeout <sec>] [--max-failovers <n>] [--home <dir>] [--probe]
  agent-stack-delegate native-begin --orchestrator <harness> --role <role> --handoff <path> --selection <route-json> --cwd <dir>
  agent-stack-delegate native-finish --handoff <path> --outcome <success|failed|blocked>
  agent-stack-delegate status --orchestrator <agy|claude|codex|omp> [--home <dir>]
  agent-stack-delegate reset  --orchestrator <agy|claude|codex|omp> [--target <harness:model>] [--home <dir>]`)
}

func runCLI(args []string, stdout, stderr io.Writer) int {
	if len(args) == 0 || args[0] == "-h" || args[0] == "--help" || args[0] == "help" {
		printUsage(stdout)
		return 0
	}

	sub := args[0]
	rest := args[1:]

	switch sub {
	case "route":
		return cmdRoute(rest, stdout, stderr)
	case "run":
		return cmdRun(rest, stdout, stderr)
	case "native-begin":
		return cmdNativeBegin(rest, stdout, stderr)
	case "native-finish":
		return cmdNativeFinish(rest, stdout, stderr)
	case "status":
		return cmdStatus(rest, stdout, stderr)
	case "reset":
		return cmdReset(rest, stdout, stderr)
	default:
		fmt.Fprintf(stderr, "unknown subcommand %q\n", sub)
		printUsage(stderr)
		return 1
	}
}

func cmdRoute(args []string, stdout, stderr io.Writer) int {
	fs := flag.NewFlagSet("route", flag.ContinueOnError)
	fs.SetOutput(stderr)
	orchestrator := fs.String("orchestrator", "", "orchestrator harness (agy|claude|codex|omp)")
	role := fs.String("role", "", "delegation role (e.g. implementer, reviewer, researcher)")
	task := fs.String("task", "", "short task summary for jev routing")
	cwd := fs.String("cwd", "", "working directory")
	home := fs.String("home", "", "override home directory")
	probe := fs.Bool("probe", false, "run --version probe on half_open targets")

	if err := fs.Parse(args); err != nil {
		return 1
	}
	if err := ValidateHarness(*orchestrator); err != nil {
		fmt.Fprintf(stderr, "error: %v\n", err)
		return 1
	}
	if strings.TrimSpace(*role) == "" {
		fmt.Fprintln(stderr, "error: --role is required")
		return 1
	}

	env := EnvironMap()
	cfg, _, err := LoadConfig(*home, *orchestrator, env)
	if err != nil {
		if errors.Is(err, ErrNotConfigured) {
			printJSON(stdout, RouteOutput{
				Status: "unconfigured",
				Source: "native",
				Reason: "delegation.json not found for orchestrator",
			})
			return 0
		}
		fmt.Fprintf(stderr, "error: %v\n", err)
		return 1
	}

	candidates := cfg.Roles[*role]
	if len(candidates) == 0 {
		printJSON(stdout, RouteOutput{
			Status: "unconfigured",
			Source: "native",
			Reason: fmt.Sprintf("role %q not configured in delegation.json", *role),
		})
		return 0
	}

	store, err := LoadCircuitStore(*home, *orchestrator)
	if err != nil {
		fmt.Fprintf(stderr, "error: %v\n", err)
		return 1
	}

	var probeFn func(string, time.Duration) error
	if *probe {
		probeFn = DefaultProbeFn
	}

	healthy, excluded, modified := FilterCandidates(candidates, store, cfg.CircuitBreaker, time.Now(), exec.LookPath, probeFn)
	if modified {
		if err := SaveCircuitStore(*home, *orchestrator, store); err != nil {
			fmt.Fprintf(stderr, "error: %v\n", err)
			return 1
		}
	}

	if len(healthy) == 0 {
		printJSON(stdout, RouteOutput{
			Status:   "unavailable",
			Source:   "none",
			Reason:   "no healthy candidates available",
			Excluded: excluded,
		})
		return 2
	}

	resolvedCwd := *cwd
	if resolvedCwd == "" {
		resolvedCwd, _ = os.Getwd()
	}

	sel := SelectTarget(context.Background(), *orchestrator, *role, *task, resolvedCwd, healthy, env, nil)
	selectedCopy := sel.Selected.Candidate
	printJSON(stdout, RouteOutput{
		Status:            "ok",
		Orchestrator:      *orchestrator,
		Role:              *role,
		Selected:          &selectedCopy,
		TargetID:          sel.Selected.TargetID,
		Source:            sel.Source,
		Reason:            sel.Reason,
		Confidence:        sel.Confidence,
		HealthyCandidates: healthy,
		Excluded:          excluded,
	})
	return 0
}

func cmdRun(args []string, stdout, stderr io.Writer) int {
	fs := flag.NewFlagSet("run", flag.ContinueOnError)
	fs.SetOutput(stderr)
	orchestrator := fs.String("orchestrator", "", "orchestrator harness (agy|claude|codex|omp)")
	role := fs.String("role", "", "delegation role")
	handoff := fs.String("handoff", "", "path to handoff markdown file")
	task := fs.String("task", "", "short task summary for jev routing")
	target := fs.String("target", "", "pin a specific configured target_id (harness:model), bypassing jev")
	selection := fs.String("selection", "", "path to successful route JSON; use its exact candidate for the first attempt")
	resumeNative := fs.Bool("resume-native", false, "continue once after a verified clean native failure")
	cwd := fs.String("cwd", "", "working directory")
	timeout := fs.Int("timeout", DefaultRunTimeoutSec, "per-attempt timeout in seconds")
	maxFailovers := fs.Int("max-failovers", DefaultMaxFailovers, "maximum automatic failovers")
	home := fs.String("home", "", "override home directory")
	probe := fs.Bool("probe", false, "run --version probe on half_open targets")

	if err := fs.Parse(args); err != nil {
		return 1
	}

	res, err := Run(context.Background(), RunOptions{
		Orchestrator: *orchestrator,
		Role:         *role,
		Handoff:      *handoff,
		Task:         *task,
		Target:       *target,
		Selection:    *selection,
		ResumeNative: *resumeNative,
		Cwd:          *cwd,
		Home:         *home,
		TimeoutSec:   *timeout,
		MaxFailovers: *maxFailovers,
		Probe:        *probe,
		Env:          EnvironMap(),
	})
	if err != nil {
		fmt.Fprintf(stderr, "error: %v\n", err)
		return 1
	}

	printJSON(stdout, res)
	switch res.Status {
	case "success", "unconfigured":
		return 0
	case "unavailable":
		return 2
	case "blocked":
		return 3
	default:
		return 1
	}
}

func cmdStatus(args []string, stdout, stderr io.Writer) int {
	fs := flag.NewFlagSet("status", flag.ContinueOnError)
	fs.SetOutput(stderr)
	orchestrator := fs.String("orchestrator", "", "orchestrator harness (agy|claude|codex|omp)")
	home := fs.String("home", "", "override home directory")

	if err := fs.Parse(args); err != nil {
		return 1
	}
	if err := ValidateHarness(*orchestrator); err != nil {
		fmt.Fprintf(stderr, "error: %v\n", err)
		return 1
	}

	env := EnvironMap()
	cbPath, err := CircuitPath(*home, *orchestrator)
	if err != nil {
		fmt.Fprintf(stderr, "error: %v\n", err)
		return 1
	}
	store, err := LoadCircuitStore(*home, *orchestrator)
	if err != nil {
		fmt.Fprintf(stderr, "error: %v\n", err)
		return 1
	}

	cfg, cfgPath, err := LoadConfig(*home, *orchestrator, env)
	if err != nil && !errors.Is(err, ErrNotConfigured) {
		fmt.Fprintf(stderr, "error: %v\n", err)
		return 1
	}

	out := StatusOutput{
		Orchestrator:       *orchestrator,
		ConfigPath:         cfgPath,
		Configured:         cfg != nil,
		CircuitBreakerPath: cbPath,
		TrackedTargets:     store.Targets,
	}

	if cfg != nil {
		cbCopy := cfg.CircuitBreaker
		out.CircuitBreaker = &cbCopy
		out.Roles = make(map[string][]StatusCandidateInfo, len(cfg.Roles))

		roleNames := make([]string, 0, len(cfg.Roles))
		for r := range cfg.Roles {
			roleNames = append(roleNames, r)
		}
		sort.Strings(roleNames)

		now := time.Now()
		cooldown := time.Duration(cfg.CircuitBreaker.CooldownSeconds) * time.Second

		for _, r := range roleNames {
			list := make([]StatusCandidateInfo, 0, len(cfg.Roles[r]))
			for _, c := range cfg.Roles[r] {
				tid := c.TargetID()
				_, lookErr := exec.LookPath(c.Harness)
				st := store.Targets[tid]
				effState := StateClosed
				if st != nil {
					effState = st.State
					if st.State == StateOpen {
						if openedAt, parseErr := time.Parse(time.RFC3339, st.OpenedAt); parseErr == nil {
							if !now.Before(openedAt.Add(cooldown)) {
								effState = StateHalfOpen
							}
						}
					}
				}
				list = append(list, StatusCandidateInfo{
					TargetID:     tid,
					Candidate:    c,
					BinaryFound:  lookErr == nil,
					CircuitState: effState,
					Details:      st,
				})
			}
			out.Roles[r] = list
		}
	}

	printJSON(stdout, out)
	return 0
}

func cmdReset(args []string, stdout, stderr io.Writer) int {
	fs := flag.NewFlagSet("reset", flag.ContinueOnError)
	fs.SetOutput(stderr)
	orchestrator := fs.String("orchestrator", "", "orchestrator harness (agy|claude|codex|omp)")
	target := fs.String("target", "", "optional target ID (<harness>:<model>) to reset; omit to reset all")
	home := fs.String("home", "", "override home directory")

	if err := fs.Parse(args); err != nil {
		return 1
	}
	if err := ValidateHarness(*orchestrator); err != nil {
		fmt.Fprintf(stderr, "error: %v\n", err)
		return 1
	}

	cbPath, err := CircuitPath(*home, *orchestrator)
	if err != nil {
		fmt.Fprintf(stderr, "error: %v\n", err)
		return 1
	}
	store, err := LoadCircuitStore(*home, *orchestrator)
	if err != nil {
		fmt.Fprintf(stderr, "error: %v\n", err)
		return 1
	}
	store.Reset(*target)
	if err := SaveCircuitStore(*home, *orchestrator, store); err != nil {
		fmt.Fprintf(stderr, "error: %v\n", err)
		return 1
	}

	resetTarget := *target
	if resetTarget == "" {
		resetTarget = "all"
	}
	printJSON(stdout, ResetOutput{
		Orchestrator:       *orchestrator,
		Target:             resetTarget,
		CircuitBreakerPath: cbPath,
		Status:             "reset",
	})
	return 0
}

func main() {
	os.Exit(runCLI(os.Args[1:], os.Stdout, os.Stderr))
}
