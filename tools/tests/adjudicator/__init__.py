import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

if __name__ == "adjudicator":
    _ADJUDICATOR_DIR = os.path.abspath(
        os.path.join(_HERE, "..", "..", "..", "hooks", "adjudicator")
    )
    if _ADJUDICATOR_DIR not in sys.path:
        sys.path.insert(0, _ADJUDICATOR_DIR)
    _ADJUDICATOR_PY = os.path.join(_ADJUDICATOR_DIR, "adjudicator.py")
    with open(_ADJUDICATOR_PY, encoding="utf-8") as _f:
        exec(compile(_f.read(), _ADJUDICATOR_PY, "exec"), globals())
