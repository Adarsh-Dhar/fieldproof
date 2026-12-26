"""Run the reproducible FieldProof synthetic evaluation harness.

Examples:
    python evaluate.py
    python evaluate.py --scenarios clean,flawed,absence,inject --iterations 2
    python evaluate.py --scenarios all --iterations 1
    python evaluate.py --scenarios clean,flawed --live --output runs/live-evaluation

The deprecated positional form `python evaluate.py 3` remains supported.
"""
from evaluation.harness import main


if __name__ == "__main__":
    raise SystemExit(main())
