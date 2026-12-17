#!/usr/bin/env python3
"""Switch the adjudicator model in installed harness rules files."""
import argparse
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

try:
    import fcntl
except ImportError:  # no locking off macOS/Linux; supported platforms only
    fcntl = None

ALIASES = ("jev", "clef", "clef-2", "clef-flash", "clef-omni")
HARNESSES = ("claude", "omp", "gemini")


class ProviderMissing(ValueError):
    """Clef requested but the harness has no saved cloudflare provider."""


def safe_read(path):
    """Open path safely (refuse symlinks and special files) for reading."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError(f"refusing to read non-regular file: {path}")
    except BaseException:
        os.close(fd)
        raise
    return os.fdopen(fd, "r", encoding="utf-8")


def read_config(name, config):
    """Read one harness config.json safely; missing file -> {}."""
    try:
        stream = safe_read(config)
    except FileNotFoundError:
        return {}
    try:
        data = json.load(stream)
    finally:
        stream.close()
    if not isinstance(data, dict):
        raise ValueError(f"invalid config object for {name}")
    return data


def read_harnesses(home):
    entries = []
    for name in HARNESSES:
        harness = home / ("." + name)
        store = harness / "agent-stack"
        config = store / "config.json"
        for path in (harness, store, config):
            if path.is_symlink():
                raise ValueError(f"refusing symlink: {path}")
        if not harness.is_dir():
            continue
        try:
            data = read_config(name, config)
        except (OSError, ValueError) as exc:
            data = exc
        entries.append((name, store, config, data))
    return entries


def write_config(store, config, data):
    store.mkdir(parents=True, exist_ok=True)
    mode = stat.S_IMODE(config.stat().st_mode) if config.exists() else 0o600
    fd, temporary = tempfile.mkstemp(prefix=".config-", dir=store)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, indent=2)
            stream.write("\n")
            os.fchmod(stream.fileno(), mode)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, config)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def switch_harness(name, store, config, alias):
    """Read-modify-write one harness config under its exclusive lock."""
    if not fcntl:
        raise OSError("locking requires fcntl (macOS/Linux)")
    store.mkdir(parents=True, exist_ok=True)
    lock_path = store / ".lock"
    lock = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(lock).st_mode):
            raise ValueError(f"refusing to use non-regular lock: {lock_path}")
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = read_config(name, config)
        if alias != "jev" and data.get("provider") != "cloudflare":
            raise ProviderMissing('clef needs "provider": "cloudflare" saved in its config.json')
        data["model"] = alias
        write_config(store, config, data)
    finally:
        os.close(lock)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--status", action="store_true")
    group.add_argument("alias", nargs="?", choices=ALIASES)
    args = parser.parse_args()
    try:
        entries = read_harnesses(Path.home())
    except (OSError, ValueError) as exc:
        print(f"Unable to switch model: {exc.__class__.__name__}: {exc}", file=sys.stderr)
        return 1
    if "AGENT_STACK_MODEL" in os.environ:
        print("Warning: AGENT_STACK_MODEL overrides the saved model.", file=sys.stderr)
    if "AGENT_STACK_CONFIG" in os.environ:
        print("Warning: AGENT_STACK_CONFIG overrides the harness config file.", file=sys.stderr)
    failed = False
    for name, store, config, data in entries:
        if isinstance(data, Exception):
            print(f"{name}: failed ({data.__class__.__name__}: {data})", file=sys.stderr)
            failed = True
            continue
        if args.status:
            model = data.get("model", "default (jev)")
            if not isinstance(model, str) or model not in (*ALIASES, "default (jev)"):
                model = "invalid model alias"
            print(f"{name}: {model}")
            continue
        try:
            switch_harness(name, store, config, args.alias)
        except ProviderMissing as exc:
            print(f"{name}: refused ({exc})", file=sys.stderr)
            failed = True
        except (OSError, ValueError) as exc:
            print(f"{name}: failed ({exc.__class__.__name__}: {exc})", file=sys.stderr)
            failed = True
        else:
            print(f"{name}: {args.alias}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
