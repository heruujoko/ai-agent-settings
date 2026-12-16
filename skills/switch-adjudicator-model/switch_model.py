#!/usr/bin/env python3
"""Switch the adjudicator model in installed harness rules files."""
import argparse
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

ALIASES = ("jev", "clef", "clef-2", "clef-flash", "clef-omni")
HARNESSES = ("claude", "omp", "gemini")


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
        if config.exists():
            with config.open(encoding="utf-8") as stream:
                data = json.load(stream)
            if not isinstance(data, dict):
                raise ValueError(f"invalid config object for {name}")
        else:
            data = {}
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
        os.replace(temporary, config)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--status", action="store_true")
    group.add_argument("alias", nargs="?", choices=ALIASES)
    args = parser.parse_args()
    try:
        entries = read_harnesses(Path.home())
        if "AGENT_STACK_MODEL" in os.environ:
            print("Warning: AGENT_STACK_MODEL overrides the saved model.", file=sys.stderr)
        if "AGENT_STACK_CONFIG" in os.environ:
            print("Warning: AGENT_STACK_CONFIG overrides the harness config file.", file=sys.stderr)
        for name, store, config, data in entries:
            if args.status:
                model = data.get("model", "default (jev)")
                if not isinstance(model, str) or model not in (*ALIASES, "default (jev)"):
                    model = "invalid model alias"
                print(f"{name}: {model}")
                continue
            if args.alias != "jev" and data.get("provider") != "cloudflare":
                print(f'Warning: {name} config.json has no "provider": "cloudflare"; '
                      'clef needs it saved there (AGENT_STACK_PROVIDER in the environment '
                      'only applies to sessions that export it).',
                      file=sys.stderr)
            data["model"] = args.alias
            write_config(store, config, data)
            print(f"{name}: {args.alias}")
    except (OSError, ValueError) as exc:
        print(f"Unable to switch model: {exc.__class__.__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
