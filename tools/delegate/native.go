package main

// Native attempts are executed by the host, not this process. The host is
// responsible for checking its actual tool schema before starting an attempt.
// A durable reservation prevents automatic replay after a crash or failure.
import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"
)

type nativeAttempt struct {
	Status         string    `json:"status"`
	Orchestrator   string    `json:"orchestrator"`
	Role           string    `json:"role"`
	Candidate      Candidate `json:"candidate"`
	Cwd            string    `json:"cwd"`
	Home           string    `json:"home"`
	Head           string    `json:"head"`
	Worktree       string    `json:"worktree_status"`
	StartedAt      string    `json:"started_at"`
	FinishedAt     string    `json:"finished_at,omitempty"`
	DirtyWorkspace bool      `json:"dirty_workspace"`
	Digest         string    `json:"workspace_digest"`
	Diagnostic     string    `json:"diagnostic,omitempty"`
}

func nativePath(handoff string) string { return handoff + ".native.json" }

// A single lock covers subprocess runs and native reservations. A process
// crash leaves the lock in place, deliberately preventing unsafe replay.
func lockHandoff(handoff string) (func(), error) {
	path := handoff + ".execution.lock"
	f, err := os.OpenFile(path, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		return nil, fmt.Errorf("handoff execution already active or unresolved: %w", err)
	}
	if err := f.Close(); err != nil {
		return nil, err
	}
	return func() { _ = os.Remove(path) }, nil
}

// Hash the whole checkout, including ignored and pre-existing dirty content.
// Fail closed on unreadable or concurrently modified files; unknown state must
// never authorize another writer. The Git index is checked independently.
func nativeWorkspaceDigest(cwd string) (string, error) {
	rootBytes, err := exec.Command("git", "-C", cwd, "rev-parse", "--show-toplevel").Output()
	if err != nil {
		return "", err
	}
	root := strings.TrimSpace(string(rootBytes))
	if root == "" {
		return "", errors.New("cannot determine worktree root")
	}
	root, err = filepath.EvalSymlinks(root)
	if err != nil {
		return "", err
	}
	h := sha256.New()
	for _, args := range [][]string{{"rev-parse", "HEAD"}, {"status", "--porcelain=v1", "-z", "--untracked-files=all"}, {"diff", "--cached", "--binary", "--no-ext-diff"}} {
		out, err := exec.Command("git", append([]string{"-C", root}, args...)...).Output()
		if err != nil {
			return "", err
		}
		fmt.Fprintf(h, "%d:", len(out))
		_, _ = h.Write(out)
	}
	err = filepath.WalkDir(root, func(path string, entry os.DirEntry, walkErr error) error {
		if walkErr != nil {
			return walkErr
		}
		rel, err := filepath.Rel(root, path)
		if err != nil {
			return err
		}
		if rel == ".git" {
			if entry.IsDir() {
				return filepath.SkipDir
			}
			return nil
		}
		info, err := os.Lstat(path)
		if err != nil {
			return err
		}
		fmt.Fprintf(h, "%d:%s:%d:", len(rel), rel, info.Mode())
		if info.Mode().IsRegular() {
			fmt.Fprintf(h, "%d:", info.Size())
			f, err := os.Open(path)
			if err != nil {
				return err
			}
			_, copyErr := io.Copy(h, f)
			after, statErr := f.Stat()
			closeErr := f.Close()
			if copyErr != nil {
				return copyErr
			}
			if statErr != nil {
				return statErr
			}
			if closeErr != nil {
				return closeErr
			}
			if info.Size() != after.Size() || !info.ModTime().Equal(after.ModTime()) || info.Mode() != after.Mode() {
				return errors.New("file changed during snapshot")
			}
		} else if info.Mode()&os.ModeSymlink != 0 {
			target, err := os.Readlink(path)
			if err != nil {
				return err
			}
			fmt.Fprintf(h, "%d:%s", len(target), target)
		} else if !info.IsDir() {
			return errors.New("unsupported special file in checkout")
		}
		return nil
	})
	if err != nil {
		return "", err
	}
	return hex.EncodeToString(h.Sum(nil)), nil
}

func cmdNativeBegin(args []string, stdout, stderr io.Writer) int {
	fs := flag.NewFlagSet("native-begin", flag.ContinueOnError)
	fs.SetOutput(stderr)
	orch := fs.String("orchestrator", "", "host harness")
	role := fs.String("role", "", "role")
	handoff := fs.String("handoff", "", "handoff path")
	selection := fs.String("selection", "", "route JSON")
	cwd := fs.String("cwd", "", "checkout")
	home := fs.String("home", "", "home override")
	if fs.Parse(args) != nil {
		return 1
	}
	fail := func(err error) int { fmt.Fprintln(stderr, "error:", err); return 1 }
	if *handoff == "" || *selection == "" || *cwd == "" || *role == "" {
		return fail(errors.New("handoff, selection, cwd and role are required"))
	}
	unlock, err := lockHandoff(*handoff)
	if err != nil {
		return fail(err)
	}
	defer unlock()
	if _, err := os.Lstat(statusFilePath(*handoff)); err == nil {
		return fail(errors.New("subprocess attempt already exists for handoff"))
	} else if !errors.Is(err, os.ErrNotExist) {
		return fail(err)
	}
	if err := ValidateHarness(*orch); err != nil {
		return fail(err)
	}
	data, err := os.ReadFile(*selection)
	if err != nil {
		return fail(err)
	}
	var route RouteOutput
	if err = json.Unmarshal(data, &route); err != nil {
		return fail(err)
	}
	if route.Status != "ok" || route.Selected == nil || route.Orchestrator != *orch || route.Role != *role || route.Selected.Harness != *orch || route.TargetID != route.Selected.TargetID() {
		return fail(errors.New("selection does not match native host, role, and candidate"))
	}
	cfg, _, err := LoadConfig(*home, *orch, EnvironMap())
	if err != nil {
		return fail(err)
	}
	store, err := LoadCircuitStore(*home, *orch)
	if err != nil {
		return fail(err)
	}
	healthy, _, _ := FilterCandidates(cfg.Roles[*role], store, cfg.CircuitBreaker, time.Now(), exec.LookPath, nil)
	found := false
	for _, h := range healthy {
		if h.Candidate == *route.Selected {
			found = true
			break
		}
	}
	if !found {
		return fail(errors.New("selected candidate changed or is unavailable"))
	}
	path, err := filepath.Abs(*cwd)
	if err != nil {
		return fail(err)
	}
	snap := captureGitSnapshot(path)
	if snap == nil || snap.head == "" {
		return fail(errors.New("cannot establish checkout snapshot"))
	}
	digest, err := nativeWorkspaceDigest(path)
	if err != nil {
		return fail(fmt.Errorf("cannot snapshot checkout: %w", err))
	}
	state := nativeAttempt{Status: "running", Orchestrator: *orch, Role: *role, Candidate: *route.Selected, Cwd: path, Home: *home, Head: snap.head, Worktree: snap.status, Digest: digest, StartedAt: time.Now().UTC().Format(time.RFC3339Nano)}
	encoded, err := json.MarshalIndent(state, "", "  ")
	if err != nil {
		return fail(err)
	}
	f, err := os.OpenFile(nativePath(*handoff), os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		return fail(fmt.Errorf("native attempt already reserved or cannot be created: %w", err))
	}
	_, err = f.Write(encoded)
	closeErr := f.Close()
	if err != nil {
		return fail(err)
	}
	if closeErr != nil {
		return fail(closeErr)
	}
	printJSON(stdout, state)
	return 0
}

func cmdNativeFinish(args []string, stdout, stderr io.Writer) int {
	fs := flag.NewFlagSet("native-finish", flag.ContinueOnError)
	fs.SetOutput(stderr)
	handoff := fs.String("handoff", "", "handoff path")
	outcome := fs.String("outcome", "", "success, failed or blocked")
	diagnostic := fs.String("diagnostic", "", "known failure category: timeout, rate_limit, auth, permission_denied, model_not_found, model_not_supported, cli_flag")
	if fs.Parse(args) != nil {
		return 1
	}
	fail := func(err error) int { fmt.Fprintln(stderr, "error:", err); return 1 }
	if *handoff == "" || (*outcome != "success" && *outcome != "failed" && *outcome != "blocked") {
		return fail(errors.New("handoff and valid outcome required"))
	}
	knownDiagnostics := map[string]string{"timeout": FailureKindTransient, "rate_limit": FailureKindTransient, "auth": FailureKindDeterministic, "permission_denied": FailureKindDeterministic, "model_not_found": FailureKindDeterministic, "model_not_supported": FailureKindDeterministic, "cli_flag": FailureKindDeterministic}
	if *diagnostic != "" {
		if _, ok := knownDiagnostics[*diagnostic]; !ok || *outcome != "failed" {
			return fail(errors.New("invalid diagnostic for outcome"))
		}
	}
	// The exclusive claim prevents a duplicate finish from updating circuit state twice.
	lock, err := os.OpenFile(nativePath(*handoff)+".finish", os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		return fail(err)
	}
	_ = lock.Close()
	data, err := os.ReadFile(nativePath(*handoff))
	if err != nil {
		return fail(err)
	}
	var state nativeAttempt
	if err := json.Unmarshal(data, &state); err != nil {
		return fail(err)
	}
	if state.Status != "running" {
		return fail(errors.New("native attempt is not running"))
	}
	after := captureGitSnapshot(state.Cwd)
	digest, digestErr := nativeWorkspaceDigest(state.Cwd)
	state.DirtyWorkspace = after == nil || after.head != state.Head || after.status != state.Worktree || digestErr != nil || state.Digest == "" || digest != state.Digest
	state.Status = *outcome
	state.Diagnostic = *diagnostic
	state.FinishedAt = time.Now().UTC().Format(time.RFC3339Nano)
	store, err := LoadCircuitStore(state.Home, state.Orchestrator)
	if err != nil {
		return fail(err)
	}
	if *outcome == "success" {
		store.RecordSuccess(state.Candidate.TargetID(), time.Now())
	}
	if *outcome == "failed" {
		cfg, _, err := LoadConfig(state.Home, state.Orchestrator, EnvironMap())
		if err != nil {
			return fail(err)
		}
		kind, signature := FailureKindTransient, ""
		if *diagnostic != "" {
			kind = knownDiagnostics[*diagnostic]
			signature = kind + ":" + *diagnostic
		}
		store.RecordClassifiedFailure(state.Candidate.TargetID(), "native attempt failed", kind, signature, cfg.CircuitBreaker.FailureThreshold, time.Now())
	}
	if *outcome != "blocked" {
		if err := SaveCircuitStore(state.Home, state.Orchestrator, store); err != nil {
			return fail(err)
		}
	}
	encoded, err := json.MarshalIndent(state, "", "  ")
	if err != nil {
		return fail(err)
	}
	if err := atomicWriteFile(nativePath(*handoff), encoded, 0600); err != nil {
		return fail(err)
	}
	printJSON(stdout, state)
	return 0
}

func consumeNativeContinuation(handoff, orchestrator, role, cwd, home string) (string, error) {
	data, err := os.ReadFile(nativePath(handoff))
	if err != nil {
		return "", err
	}
	var state nativeAttempt
	if err := json.Unmarshal(data, &state); err != nil {
		return "", err
	}
	path, err := filepath.Abs(cwd)
	if err != nil {
		return "", err
	}
	if state.Status != "failed" || state.Diagnostic == "" || state.DirtyWorkspace || state.Cwd != path || state.Orchestrator != orchestrator || state.Role != role || state.Home != home || state.Digest == "" || strings.TrimSpace(state.Candidate.TargetID()) == "" {
		return "", errors.New("native attempt is not eligible for continuation")
	}
	digest, err := nativeWorkspaceDigest(path)
	if err != nil || digest != state.Digest {
		return "", errors.New("checkout changed or cannot be verified since native attempt")
	}
	f, err := os.OpenFile(nativePath(handoff)+".resume", os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		return "", fmt.Errorf("continuation already claimed or unavailable: %w", err)
	}
	if err := f.Close(); err != nil {
		return "", err
	}
	return state.Candidate.TargetID(), nil
}
