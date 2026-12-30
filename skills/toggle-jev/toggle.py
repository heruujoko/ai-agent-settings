#!/usr/bin/env python3
"""Enable or disable the jev permission hook for Claude, Antigravity, and OMP."""
import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('on', 'off', 'status'))
    parser.add_argument('--harness', choices=('claude', 'agy', 'omp', 'all'), default='all')
    args = parser.parse_args()
    harnesses = {'claude': '.claude', 'agy': '.gemini', 'omp': '.omp'}
    for name, directory in harnesses.items():
        if args.harness not in ('all', name):
            continue
        flag = Path.home() / directory / 'agent-stack' / 'hook-off'
        if args.action == 'off':
            flag.parent.mkdir(parents=True, exist_ok=True)
            flag.touch(exist_ok=True)
        elif args.action == 'on':
            flag.unlink(missing_ok=True)
        print(f"{name}: {'off' if flag.exists() else 'on'}")


if __name__ == '__main__':
    main()
