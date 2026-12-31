#!/usr/bin/env python3
"""PreToolUse hook: ask a jev decide endpoint to verdict each tool call.

Outputs classic control JSON, native verdict JSON for Claude and OMP, and
Antigravity PreToolUse JSON under --agy. Codex uses hookSpecificOutput; a
human ask first triggers one intent-aware re-ask with the user's request,
then a denial that directs the model to ask the user in chat for approval
(no GUI dialog). Codex PermissionRequest emits a decision only for an
actual jev verdict.
"""
import json
import math
import os
import re
import sys
import urllib.request
import urllib.error

# Import profiles from the same directory
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import profiles
import clef_circuit

CHOICE_MAP = {"allowed": "allow", "rejected": "deny", "human_ask": "ask"}
MAX_INPUT_BYTES = 8192
DEFAULT_ENDPOINT = "https://jevtypesafeai.com/api/v1/decide"
DEFAULT_JEV_URL = DEFAULT_ENDPOINT  # backwards compatibility alias
DEFAULT_SAFE_TOOLS = ["Read", "Glob", "Grep", "TodoWrite",
                      "TaskCreate", "TaskUpdate", "TaskList", "TaskGet"]
AGY_SAFE_TOOLS = ["read_file", "view_file", "grep_search",
                  "find_by_name", "list_dir", "update_steps"]
DEFAULT_SAFE_COMMANDS = ["git status", "pwd"]
MODEL_ALIASES = {"jev": "typesafe/jev", **{
    name: f"@cf/cloudflare/{name}"
    for name in ("clef", "clef-2", "clef-flash", "clef-omni")
}}
VERDICT_CRITERIA = {
    "allowed": "clearly safe, bounded, and routine for this profile",
    "rejected": "clearly unsafe, destructive, or against the user's interest",
    "human_ask": "uncertain, sensitive, or needing human judgment",
}


def _get_env_var(env, suffix, default=None):
    """Retrieve AGENT_STACK_<suffix>."""
    key = f"AGENT_STACK_{suffix}"
    if key in env:
        return env[key]
    return default


def parse_mode(argv):
    if argv == []:
        return "classic"
    if argv in (["--claude"], ["--claude", "--autonomous"]):
        return "claude"
    if argv == ["--agy"]:
        return "agy"
    if argv == ["--codex"]:
        return "codex"
    if argv == ["--codex-permission"]:
        return "codex-permission"
    if argv == ["--omp"]:
        return "omp"
    raise ValueError("invalid CLI arguments")


def normalize_payload(payload, harness="claude"):
    if harness in ("claude", "codex", "omp"):
        return payload
    if harness != "agy":
        raise ValueError(f"unknown harness: {harness}")
    if not isinstance(payload, dict):
        raise ValueError("invalid agy payload")
    tool_call = payload.get("toolCall")
    if not isinstance(tool_call, dict):
        raise ValueError("missing or invalid toolCall")
    name = tool_call.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("missing or invalid toolCall.name")
    args = tool_call.get("args")
    if args is None:
        args = {}
    elif not isinstance(args, dict):
        raise ValueError("invalid toolCall.args")
    cwd = payload.get("cwd", "")
    if cwd is None:
        cwd = ""
    elif not isinstance(cwd, str):
        raise ValueError("invalid cwd")
    return {"tool_name": name, "tool_input": args, "cwd": cwd}


def load_config(env=None, harness="claude", home=None):
    if harness not in ("claude", "agy", "codex", "omp"):
        raise ValueError(f"unknown harness: {harness}")
    env = os.environ if env is None else env
    default_safe_tools = AGY_SAFE_TOOLS if harness == "agy" else DEFAULT_SAFE_TOOLS
    try:
        timeout = int(_get_env_var(env, "TIMEOUT", "10"))
        confidence = float(_get_env_var(env, "MIN_CONFIDENCE", "0.5"))
    except ValueError as exc:
        raise ValueError("invalid numeric setting") from exc
    if timeout <= 0 or not math.isfinite(confidence) or not 0 <= confidence <= 1:
        raise ValueError("invalid timeout or confidence threshold")
    resolved_home = home if home is not None else env.get("HOME")
    path = _get_env_var(env, "CONFIG") or os.path.join(
        profiles.store_dir(home=resolved_home, harness=harness), "config.json"
    )
    rules = {}
    if os.path.exists(path):
        with open(path) as f:
            rules = json.load(f)
        if not isinstance(rules, dict) or set(rules) - {"safe_tools", "safe_commands",
                                                        "provider", "model"}:
            raise ValueError(
                "rules file may only replace safe_tools, safe_commands, provider, and model")
        for key, values in rules.items():
            if key == "provider":
                if values not in ("hosted", "cloudflare"):
                    raise ValueError("invalid AGENT_STACK_PROVIDER")
                continue
            if key == "model":
                if not isinstance(values, str) or values not in MODEL_ALIASES:
                    raise ValueError("invalid model alias in rules file")
                continue
            defaults = default_safe_tools if key == "safe_tools" else DEFAULT_SAFE_COMMANDS
            if (not isinstance(values, list) or not all(isinstance(v, str) for v in values)
                    or any(v not in defaults for v in values)):
                raise ValueError(f"invalid {key} fast-path rules")
    provider = _get_env_var(env, "PROVIDER") or rules.get("provider") or "hosted"
    if provider not in ("hosted", "cloudflare"):
        raise ValueError("invalid AGENT_STACK_PROVIDER")
    model = _get_env_var(env, "MODEL") or None
    if model is None:
        alias = rules.get("model", "jev")
        if provider == "hosted" and alias != "jev":
            raise ValueError("clef models require the cloudflare provider")
        model = MODEL_ALIASES[alias] if provider == "cloudflare" else "jev-latest"
    cfg = {
        "provider": provider,
        "model": model,
        "timeout": timeout,
        "min_confidence": confidence,
        "safe_tools": default_safe_tools,
        "safe_commands": DEFAULT_SAFE_COMMANDS,
    }
    if provider == "cloudflare":
        account = env.get("CLOUDFLARE_ACCOUNT_ID", "")
        if not account or not account.isalnum():
            raise ValueError("invalid CLOUDFLARE_ACCOUNT_ID")
        endpoint = (f"https://api.cloudflare.com/client/v4"
                    f"/accounts/{account}/ai/run")
        cfg["endpoint"] = endpoint
        cfg["jev_url"] = endpoint  # backwards compatibility alias
        cfg["api_key"] = env.get("CLOUDFLARE_API_TOKEN", "")
    else:
        endpoint = (_get_env_var(env, "ENDPOINT")
                    or _get_env_var(env, "API_URL")
                    or _get_env_var(env, "JEV_URL")
                    or DEFAULT_ENDPOINT)
        cfg["endpoint"] = endpoint
        cfg["jev_url"] = endpoint  # backwards compatibility alias
        cfg["api_key"] = (_get_env_var(env, "API_KEY")
                          or env.get("JEV_API_KEY", ""))
    cloudflare_env_present = bool(env.get("CLOUDFLARE_ACCOUNT_ID")
                                  or env.get("CLOUDFLARE_API_TOKEN"))
    cfg["key_hint"] = ""
    if not cfg["api_key"]:
        if provider == "cloudflare":
            cfg["key_hint"] = (
                "cloudflare: CLOUDFLARE_API_TOKEN not set; see the setup-cloudflare skill "
                "or run: ./tools/stack doctor"
            )
        elif cloudflare_env_present:
            cfg["key_hint"] = (
                "CLOUDFLARE_* credentials present but AGENT_STACK_PROVIDER is not cloudflare "
                "(defaulting to hosted); set AGENT_STACK_PROVIDER=cloudflare — see "
                "setup-cloudflare skill"
            )
        else:
            cfg["key_hint"] = (
                "hosted: AGENT_STACK_API_KEY not set; see the setup-cloudflare skill "
                "or run: ./tools/stack doctor"
            )
    if "safe_tools" in rules:
        cfg["safe_tools"] = rules["safe_tools"]
    if "safe_commands" in rules:
        cfg["safe_commands"] = rules["safe_commands"]
    return cfg


def map_answer(answer, min_confidence):
    """jev answers.verdict -> permissionDecision, or None if unusable.

    Missing, non-numeric, non-finite, or out-of-range confidence cannot approve
    a tool call; a confidence below the threshold asks the human.
    """
    if not isinstance(answer, dict) or answer.get("type") != "choice":
        return None
    decision = CHOICE_MAP.get(answer.get("choice"))
    if decision is None:
        return None
    confidence = answer.get("confidence")
    if (type(confidence) not in (int, float) or not math.isfinite(confidence)
            or not 0 <= confidence <= 1 or confidence < min_confidence):
        return "ask"
    return decision


def build_request(payload, cfg, profile=None, harness="claude", home=None, autonomous=False):
    tool = payload.get("tool_name", "")
    raw = json.dumps(payload.get("tool_input", {}), default=str, ensure_ascii=False)
    if len(raw.encode("utf-8")) > MAX_INPUT_BYTES:
        raise ValueError("tool input exceeds agent-stack budget")
    # evaluate() returns ask before calling this builder when the input is too large.
    if profile is None:
        profile = profiles.load(home=home, harness=harness)
    instructions = profiles.SECURITY + " " + profile["guidance"]
    if autonomous:
        instructions += " " + profiles.AUTONOMOUS
    state = {"cwd": payload.get("cwd", ""), "tool": tool, "input": raw}
    if profile["custom"] is not None:
        state["custom_profile"] = profile["custom"]
    core = {
        "state": state,
        "questions": {
            "verdict": {
                "type": "choice",
                "instructions": instructions,
                "criteria": VERDICT_CRITERIA,
            }
        },
    }
    # Cloudflare /ai/run wraps state+questions inside "input" (live-proven envelope)
    if cfg["provider"] == "cloudflare":
        return {"model": cfg["model"], "input": core}
    return {"model": cfg["model"], **core}


def extract_answer(data, provider):
    """Only completed, error-free Cloudflare responses can yield a verdict."""
    if provider == "cloudflare":
        if not isinstance(data, dict) or not isinstance(data.get("result"), dict):
            raise ValueError("invalid Cloudflare envelope")
        if (data.get("success") is not True or data.get("errors") != []
                or (("result" in data["result"] or "state" in data["result"])
                    and data["result"].get("state") != "Completed")):
            raise ValueError("Cloudflare did not complete successfully")
        data = data["result"]
        if "result" in data:
            data = data["result"]
    return data["answers"]["verdict"]


def real_post(body, cfg):
    headers = {"Content-Type": "application/json"}
    if cfg["provider"] == "cloudflare":
        headers["cf-aig-gateway-id"] = "default"
    if cfg["api_key"]:
        headers["Authorization"] = f"Bearer {cfg['api_key']}"
    target_url = cfg.get("endpoint") or cfg.get("jev_url")
    req = urllib.request.Request(target_url, data=json.dumps(body).encode(),
                                 headers=headers)
    with urllib.request.urlopen(req, timeout=cfg["timeout"]) as resp:
        data = json.load(resp)
    return extract_answer(data, cfg["provider"])


def hook_off(harness):
    """The persistent switch belongs only to installed Claude, Agy, and OMP hooks."""
    return os.path.exists(os.path.join(profiles.store_dir(harness=harness), "hook-off"))


def changes_hook_switch(payload):
    """Require consent for visible switch mutations before permission fast paths."""
    tool = payload.get("tool_name", "")
    inputs = payload.get("tool_input") or {}
    if not isinstance(inputs, dict):
        return False
    # Treat a reference in an edit-capable tool conservatively; reads remain reads.
    raw = json.dumps(inputs, default=str, ensure_ascii=False)
    if "hook-off" in raw and tool not in ("Read", "read_file", "view_file", "Glob", "Grep", "grep_search", "find_by_name", "list_dir"):
        return True
    if tool not in ("Bash", "run_command"):
        return False
    command = inputs.get("command", inputs.get("CommandLine", ""))
    return isinstance(command, str) and bool(re.search(r"(?:^|[/\s])toggle\.py(?:[\s'\"]|$).*?\b(?:on|off)\b", command))


def post_clef(body, cfg, post, home, harness):
    """Route Clef requests and retry only a transport 429 with jev."""
    circuit = None
    route = "clef"
    try:
        circuit = clef_circuit.Circuit(cfg, home, harness)
        route = circuit.route()
    except (OSError, ValueError, TypeError):
        if circuit:
            circuit.close()
        circuit = None
    fallback = "open circuit" if route == "open" else None
    try:
        if not fallback:
            throttled = False
            try:
                answer = post(body, cfg)
            except urllib.error.HTTPError as exc:
                if exc.code != 429:
                    raise
                throttled = True
                fallback = "Clef 429"
                try:
                    if circuit:
                        circuit.throttle(clef_circuit.retry_delay(exc.headers))
                except (OSError, ValueError, TypeError):
                    pass
                finally:
                    exc.close()
            finally:
                if circuit and not throttled:
                    try:
                        circuit.recovered()
                    except (OSError, ValueError, TypeError):
                        pass
            if not fallback:
                return answer, None
        fallback_cfg = dict(cfg, model=MODEL_ALIASES["jev"])
        fallback_body = dict(body, model=MODEL_ALIASES["jev"])
        try:
            return post(fallback_body, fallback_cfg), fallback
        except urllib.error.HTTPError as exc:
            exc.close()
            return None, fallback
        except (ValueError, OSError, KeyError, TypeError):
            return None, fallback
    finally:
        if circuit:
            circuit.close()


def evaluate_native(payload, cfg, post, profile=None, harness="claude", home=None,
                    autonomous=False):
    """Return decision, reason, and whether explicit native consent may resolve an ask."""
    if harness in ("claude", "agy", "omp") and changes_hook_switch(payload):
        return "ask", "changing jev hook state requires permission", False
    if profile is None:
        profile = profiles.load(home=home, harness=harness)  # raises on corrupt storage -> ask via main()
    tool = payload.get("tool_name", "")
    if harness != "codex" and tool in cfg["safe_tools"]:
        return "allow", "fast path: safe tool", False
    if harness in ("claude", "omp") and tool == "Bash":
        cmd = (payload.get("tool_input") or {}).get("command", "")
        if cmd in cfg["safe_commands"]:
            return "allow", "fast path: safe command", False
    elif harness == "agy" and tool == "run_command":
        tool_input = payload.get("tool_input") or {}
        if (not tool_input.get("BypassSandbox")
                and not tool_input.get("IsDaemon")
                and tool_input.get("CommandLine", "") in cfg["safe_commands"]):
            return "allow", "fast path: safe command", False
    raw = json.dumps(payload.get("tool_input", {}), default=str, ensure_ascii=False)
    if len(raw.encode("utf-8")) > MAX_INPUT_BYTES:
        return "ask", "tool input exceeds agent-stack budget", False
    if not cfg["api_key"]:
        return "ask", cfg.get("key_hint") or "provider API key not set", False
    body = build_request(payload, cfg, profile=profile, harness=harness, home=home,
                         autonomous=autonomous)
    eligible_clef = (cfg["provider"] == "cloudflare" and
                     cfg["model"] in {v for k, v in MODEL_ALIASES.items() if k != "jev"})
    if eligible_clef:
        answer, fallback = post_clef(body, cfg, post, home, harness)
    else:
        answer, fallback = post(body, cfg), None
    decision = map_answer(answer, cfg["min_confidence"])
    if decision is None:
        return "ask", "unusable jev answer" + (f" ({fallback})" if fallback else ""), False
    choice = answer.get("choice")
    confidence = answer.get("confidence")
    eligible = (choice == "human_ask" and type(confidence) in (int, float)
                and math.isfinite(confidence) and cfg["min_confidence"] <= confidence <= 1)
    family = "jev" if fallback else ("clef" if cfg["model"].split("/")[-1].startswith("clef") else "jev")
    marker = "[l3] " if autonomous else ""
    suffix = f" ({fallback})" if fallback else ""
    return decision, f"{marker}{family}: {choice} (confidence {confidence}){suffix}", eligible


def evaluate(payload, cfg, post, profile=None, harness="claude", home=None, autonomous=False):
    """Classic hook contract: (permissionDecision, reason)."""
    return evaluate_native(payload, cfg, post, profile=profile, harness=harness, home=home,
                           autonomous=autonomous)[:2]


def emit(decision, reason="", respect_saved_permission=False, mode=None):
    if mode is None:
        mode = parse_mode(sys.argv[1:])
    if mode == "agy":
        agy_decision = (
            "ask" if decision == "ask" and respect_saved_permission
            else "force_ask" if decision == "ask"
            else decision
        )
        json.dump({"decision": agy_decision, "reason": reason}, sys.stdout)
        sys.stdout.write("\n")
        return
    if mode == "codex-permission":
        if decision not in ("allow", "deny"):
            json.dump({}, sys.stdout)
        else:
            verdict = {"behavior": decision}
            if decision == "deny":
                verdict["message"] = reason
            json.dump({"hookSpecificOutput": {
                "hookEventName": "PermissionRequest", "decision": verdict,
            }}, sys.stdout)
        sys.stdout.write("\n")
        return
    if mode == "codex":
        if decision == "allow":
            json.dump({}, sys.stdout)
            sys.stdout.write("\n")
            return
        json.dump({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }}, sys.stdout)
        sys.stdout.write("\n")
        return
    if mode in ("claude", "omp"):
        json.dump({"decision": decision, "reason": reason,
                   "respect_saved_permission": respect_saved_permission}, sys.stdout)
        sys.stdout.write("\n")
        return
    json.dump({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": decision,
        "permissionDecisionReason": reason,
    }}, sys.stdout)
    sys.stdout.write("\n")


def safe_error_message(exc):
    """Include useful error text without echoing configured credentials."""
    message = str(exc)
    secrets = [value for key, value in os.environ.items()
               if (key.startswith(("AGENT_STACK_", "CLOUDFLARE_", "TRIBUNAL_"))
                   or key in ("JEV_API_KEY", "CCV_API_KEY")) and value]
    for secret in sorted(secrets, key=len, reverse=True):
        message = message.replace(secret, "[REDACTED]")
    return message[:200]


def main():
    try:
        mode = parse_mode(sys.argv[1:])
        # argv only: the payload, environment, and config can never enable this.
        autonomous = "--autonomous" in sys.argv[1:]
        payload = json.load(sys.stdin)
    except Exception as exc:
        if sys.argv[1:] == ["--codex-permission"]:
            emit("ask", mode="codex-permission")
            return
        if sys.argv[1:] == ["--codex"]:
            emit("deny", f"agent-stack invalid hook input: {type(exc).__name__}", mode="codex")
            return
        print(f"agent-stack: {type(exc).__name__}", file=sys.stderr)
        sys.exit(1)

    harness = "codex" if mode == "codex-permission" else (
        mode if mode in ("agy", "codex", "omp") else "claude")
    try:
        if mode in ("claude", "agy", "omp") and hook_off(harness):
            return
        normalized = normalize_payload(payload, harness=harness)
        if mode in ("claude", "agy", "omp") and changes_hook_switch(normalized):
            emit("ask", "changing jev hook state requires permission", mode=mode)
            return
        cfg = load_config(harness=harness)
        posted = False

        def post_permission(payload, config):
            nonlocal posted
            payload = dict(payload)
            core = dict(payload["input"]) if config["provider"] == "cloudflare" else payload
            if config["provider"] == "cloudflare":
                payload["input"] = core
            core["state"] = dict(core["state"])
            core["questions"] = dict(core["questions"])
            core["questions"]["verdict"] = dict(core["questions"]["verdict"])
            core["state"]["hook_event"] = "PermissionRequest"
            core["state"]["approval_scope"] = "unknown"
            core["state"]["permission_mode"] = normalized.get("permission_mode")
            core["questions"]["verdict"]["instructions"] += (
                " This is a permission approval request that may grant sandbox or "
                "network escalation. Evaluate the permission grant and its scope, "
                "not only the command. The exact grant scope is unavailable."
            )
            result = real_post(payload, config)
            posted = True
            return result

        decision, reason, eligible = evaluate_native(
            normalized, cfg, post_permission if mode == "codex-permission" else real_post,
            harness=harness, autonomous=autonomous)
        if mode == "codex-permission" and not posted:
            decision = "ask"
        # Codex's documented PermissionRequest payload does not identify the
        # exact grant scope. An allow cannot authorize an unknown grant.
        if mode == "codex-permission" and decision == "allow":
            decision = "ask"
        emit(decision, reason, eligible, mode=mode)
    except urllib.error.HTTPError as exc:
        try:
            emit("ask", f"agent-stack unavailable: HTTP {exc.code}", mode=mode)
        finally:
            exc.close()
    except (ValueError, OSError, KeyError, TypeError) as exc:
        # Known config/provider/transport errors should force a human prompt.
        emit("ask", f"agent-stack unavailable: {type(exc).__name__}: {safe_error_message(exc)}", mode=mode)
    except Exception as exc:  # Codex must return an explicit denial
        if mode == "codex-permission":
            emit("ask", mode=mode)
            return
        if mode == "codex":
            emit("deny", f"agent-stack unavailable: {type(exc).__name__}", mode=mode)
            return
        print(f"agent-stack: {type(exc).__name__}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
