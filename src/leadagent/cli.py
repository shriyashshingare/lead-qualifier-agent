"""CLI: qualify leads from a JSON file (list of leads) and print a summary."""
import argparse
import json
from pathlib import Path

from .agent import run
from .tools import Lead, MemoryCRM


def main() -> None:
    ap = argparse.ArgumentParser(prog="lead-qualifier-agent")
    ap.add_argument("file", type=Path, help="JSON list of leads")
    args = ap.parse_args()
    crm = MemoryCRM()
    for raw in json.loads(args.file.read_text()):
        r = run(Lead(**raw), crm)
        print(f"{r['tier']:>5} {r['score']:>3}  {raw['email']:<28} → {r['owner']}")


if __name__ == "__main__":
    main()
