#!/usr/bin/env python3
"""Codex-only prompt intent capture and one-time approval dialog helpers."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


ID_PATTERN = re.compile(r"[A-Za-z0-9._:-]{1,128}\Z")
APPLE_SCRIPT = '''on run argv
    try
        set result to display dialog (item 2 of argv) with title (item 1 of argv) buttons {"Deny", "Allow"} default button "Deny" giving up after 120
        if gave up of result then return "deny"
        return button returned of result
    on error number -128
        return "deny"
    end try
end run'''


def _stdin_json():
    stream = getattr(sys.stdin, "buffer", None)
    raw = stream.read() if stream is not None else sys.stdin.read().encode("utf-8")
    return json.loads(raw.decode("utf-8", "replace"))


def _valid_id(value):
    return isinstance(value, str) and ID_PATTERN.fullmatch(value) is not None


def capture_user_prompt(data, home=None):
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    session_id, turn_id, prompt = (data.get("session_id"), data.get("turn_id"),
                                   data.get("prompt"))
    if not _valid_id(session_id) or not _valid_id(turn_id):
        raise ValueError("invalid session_id or turn_id")
    if not isinstance(prompt, str):
        raise ValueError("invalid prompt")
    base = Path(home or os.environ.get("HOME", "")) / ".codex" / "agent-stack" / "intent"
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(base, 0o700)
    fd, temporary = tempfile.mkstemp(prefix=".intent-", dir=str(base))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as target:
            json.dump({"turn_id": turn_id, "prompt": prompt[:2000]}, target,
                      ensure_ascii=False)
            target.flush()
            os.fsync(target.fileno())
        os.replace(temporary, base / f"{session_id}.json")
    except BaseException:
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def load_intent(session_id, home=None):
    """Return (prompt, data) for the session, or (None, None)."""
    if not _valid_id(session_id):
        return None, None
    path = Path(home or os.environ.get("HOME", "")) / ".codex" / "agent-stack" / "intent" / f"{session_id}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        prompt = data.get("prompt")
        if isinstance(prompt, str) and _valid_id(data.get("turn_id")):
            return prompt[:2000], data
    except (OSError, ValueError):
        pass
    return None, None


def clear_intent(session_id, home=None):
    if not _valid_id(session_id):
        return
    path = Path(home or os.environ.get("HOME", "")) / ".codex" / "agent-stack" / "intent" / f"{session_id}.json"
    try:
        path.unlink()
    except OSError:
        pass


def run_dialog(title, lines, home=None):
    """Return allow only for an explicit Allow button response."""
    try:
        message = "\n".join(str(line) for line in lines)
        result = subprocess.run(
            ["osascript", "-e", APPLE_SCRIPT, str(title)[:200], message[:2000]],
            capture_output=True, text=True, timeout=125, check=False,
        )
        if result.returncode == 0 and result.stdout.strip() in ("Allow", "button returned:Allow"):
            return "allow"
    except (OSError, subprocess.SubprocessError):
        pass
    return "deny"


def main(argv=None):
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--user-prompt", action="store_true")
    group.add_argument("--ask-dialog", action="store_true")
    args = parser.parse_args(argv)
    try:
        data = _stdin_json()
        if args.user_prompt:
            capture_user_prompt(data)
            return 0
        if not isinstance(data, dict) or not isinstance(data.get("title"), str) \
                or not isinstance(data.get("lines"), list):
            raise ValueError("invalid dialog request")
        print(run_dialog(data["title"], data["lines"]))
        return 0
    except Exception as exc:
        print(f"agent-stack: Codex intent/approval {type(exc).__name__}", file=sys.stderr)
        if args.ask_dialog:
            print("deny")
            return 0
        return 1


if __name__ == "__main__":
    sys.exit(main())
