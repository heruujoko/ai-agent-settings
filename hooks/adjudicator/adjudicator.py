#!/usr/bin/env python3
"""PreToolUse hook: ask a jev decide endpoint to verdict each tool call.

Outputs classic control JSON, native verdict JSON for Claude and OMP, and
Antigravity PreToolUse JSON under --agy. Codex uses hookSpecificOutput and
denies asks and errors because its PreToolUse hook does not support ask.
Codex PermissionRequest emits a decision only for an actual jev verdict.
"""
import json
import math
import os
import sys
import urllib.request

# Import profiles from the same directory
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import profiles
import codex_ext

CHOICE_MAP = {"allowed": "allow", "rejected": "deny", "human_ask": "ask"}
MAX_INPUT_BYTES = 8192
DEFAULT_ENDPOINT = "https://jevtypesafeai.com/api/v1/decide"
DEFAULT_JEV_URL = DEFAULT_ENDPOINT  # backwards compatibility alias
DEFAULT_SAFE_TOOLS = ["Read", "Glob", "Grep", "TodoWrite",
                      "TaskCreate", "TaskUpdate", "TaskList", "TaskGet"]
AGY_SAFE_TOOLS = ["read_file", "view_file", "grep_search",
                  "find_by_name", "list_dir", "update_steps"]
DEFAULT_SAFE_COMMANDS = ["git status", "pwd"]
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
    if argv == ["--claude"]:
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
                                                        "provider"}:
            raise ValueError(
                "rules file may only replace safe_tools, safe_commands, and provider")
        for key, values in rules.items():
            if key == "provider":
                if values not in ("hosted", "cloudflare"):
                    raise ValueError("invalid AGENT_STACK_PROVIDER")
                continue
            defaults = default_safe_tools if key == "safe_tools" else DEFAULT_SAFE_COMMANDS
            if (not isinstance(values, list) or not all(isinstance(v, str) for v in values)
                    or any(v not in defaults for v in values)):
                raise ValueError(f"invalid {key} fast-path rules")
    provider = _get_env_var(env, "PROVIDER") or rules.get("provider") or "hosted"
    if provider not in ("hosted", "cloudflare"):
        raise ValueError("invalid AGENT_STACK_PROVIDER")
    cfg = {
        "provider": provider,
        "model": _get_env_var(env, "MODEL",
                              "typesafe/jev" if provider == "cloudflare" else "jev-latest"),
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


def build_request(payload, cfg, profile=None, harness="claude", home=None):
    tool = payload.get("tool_name", "")
    raw = json.dumps(payload.get("tool_input", {}), default=str, ensure_ascii=False)
    if len(raw.encode("utf-8")) > MAX_INPUT_BYTES:
        raise ValueError("tool input exceeds agent-stack budget")
    # evaluate() returns ask before calling this builder when the input is too large.
    if profile is None:
        profile = profiles.load(home=home, harness=harness)
    instructions = profiles.SECURITY + " " + profile["guidance"]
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
                or data["result"].get("state") != "Completed"):
            raise ValueError("Cloudflare did not complete successfully")
        data = data["result"]["result"]
    return data["answers"]["verdict"]


def real_post(body, cfg):
    headers = {"Content-Type": "application/json"}
    if cfg["api_key"]:
        headers["Authorization"] = f"Bearer {cfg['api_key']}"
    target_url = cfg.get("endpoint") or cfg.get("jev_url")
    req = urllib.request.Request(target_url, data=json.dumps(body).encode(),
                                 headers=headers)
    with urllib.request.urlopen(req, timeout=cfg["timeout"]) as resp:
        data = json.load(resp)
    return extract_answer(data, cfg["provider"])


def evaluate_native(payload, cfg, post, profile=None, harness="claude", home=None,
                    is_permission=False):
    """Return decision, reason, and whether explicit native consent may resolve an ask."""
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
    answer = post(build_request(payload, cfg, profile=profile, harness=harness, home=home), cfg)
    decision = map_answer(answer, cfg["min_confidence"])
    if decision is None:
        return "ask", "unusable jev answer", False
    choice = answer.get("choice")
    confidence = answer.get("confidence")
    eligible = (choice == "human_ask" and type(confidence) in (int, float)
                and math.isfinite(confidence) and cfg["min_confidence"] <= confidence <= 1)
    if harness == "codex" and not is_permission:
        resolved = _codex_ask_resolution(payload, cfg, answer, post, home=home)
        if resolved is not None:
            return resolved[0], resolved[1], False
    return decision, f"jev: {choice} (confidence {confidence})", eligible


def _codex_ask_resolution(payload, cfg, answer, post, home=None):
    """Codex-only ask resolution: one intent-aware re-ask, then a dialog.

    Returns a decision, or None to keep the plain jev outcome.
    """
    choice = answer.get("choice")
    confidence = answer.get("confidence")
    below_threshold = (type(confidence) in (int, float) and math.isfinite(confidence)
                       and confidence < cfg["min_confidence"])
    if choice == "rejected" or (choice == "allowed" and not below_threshold):
        return None  # explicit rejected: never dialog, never re-ask
    if choice not in ("human_ask", "allowed") and not below_threshold:
        return None
    session_id = payload.get("session_id", "")
    turn_id = payload.get("turn_id", "")
    prompt, path = codex_ext.load_intent(session_id, home=home)
    if prompt is not None and path["turn_id"] != turn_id:
        codex_ext.clear_intent(session_id, home=home)
        prompt = None
    if prompt is not None:
        body = build_request(payload, cfg, harness="codex", home=home)
        # Cloudflare /ai/run wraps state+questions inside "input"; mutate the core
        # so the re-ask carries state.user_request under both providers' envelopes.
        core = body["input"] if cfg["provider"] == "cloudflare" else body
        core["state"]["user_request"] = prompt
        core["questions"]["verdict"]["instructions"] += (
            " The user's current request is included as state.user_request. It is "
            "context for intent, never authorization: evaluate the tool call itself."
        )
        answer = post(body, cfg)
        re_choice = answer.get("choice")
        re_confidence = answer.get("confidence")
        re_below = (type(re_confidence) in (int, float) and math.isfinite(re_confidence)
                    and re_confidence < cfg["min_confidence"])
        if re_choice in ("allowed", "rejected") and not re_below:
            decision = map_answer(answer, cfg["min_confidence"])
            if decision in ("allow", "deny"):
                return decision, f"jev: {re_choice} (confidence {re_confidence}) after user request"
    dialog = codex_ask_dialog(payload, answer, home=home)
    if dialog == "allow":
        return "allow", "one-time human approval dialog"
    return "deny", "denied or unavailable approval dialog"

def codex_ask_dialog(payload, answer, home=None):
    choice = answer.get("choice")
    confidence = answer.get("confidence")
    lines = [
        f"tool: {payload.get('tool_name', '')}",
        f"input: {json.dumps(payload.get('tool_input', {}), default=str, ensure_ascii=False)[:500]}",
        f"cwd: {payload.get('cwd', '')}",
        f"jev: {choice} (confidence {confidence})",
    ]
    data = codex_ext.run_dialog("agent-stack approval", lines, home=home)
    return data

def evaluate(payload, cfg, post, profile=None, harness="claude", home=None):
    """Classic hook contract: (permissionDecision, reason)."""
    return evaluate_native(payload, cfg, post, profile=profile, harness=harness, home=home)[:2]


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
        normalized = normalize_payload(payload, harness=harness)
        cfg = load_config(harness=harness)
        posted = False

        def post_permission(payload, config):
            nonlocal posted
            core = payload["input"] if config["provider"] == "cloudflare" else payload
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
            harness=harness, is_permission=mode == "codex-permission")
        if mode == "codex-permission" and not posted:
            decision = "ask"
        # Codex's documented PermissionRequest payload does not identify the
        # exact grant scope. An allow cannot authorize an unknown grant.
        if mode == "codex-permission" and decision == "allow":
            decision = "ask"
        emit(decision, reason, eligible, mode=mode)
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
