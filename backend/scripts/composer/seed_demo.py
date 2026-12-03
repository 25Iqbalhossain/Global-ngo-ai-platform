"""Create the fictional demo SQLite database.

    python -m scripts.seed_demo                 # -> data/demo.sqlite
    python -m scripts.seed_demo --out /tmp/x.sqlite --seed 7
"""
from __future__ import annotations

import argparse
from pathlib import Path

from composer.db.demo_seed import build

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "demo.sqlite")
    ap.add_argument("--seed", type=int, default=20261103)
    args = ap.parse_args()
    stats = build(args.out, seed=args.seed)
    print(f"demo database written to {args.out}: {stats}")


if __name__ == "__main__":
    main()
