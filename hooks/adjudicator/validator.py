#!/usr/bin/env python3
"""Backwards compatibility wrapper for adjudicator."""
import os
import sys

_here = os.path.dirname(os.path.abspath(__file__))
if _here not in sys.path:
    sys.path.insert(0, _here)

from adjudicator import *  # noqa: F401,F403

if __name__ == "__main__":
    from adjudicator import main
    main()
