import argparse
import json
import random
from pathlib import Path

from data import read_jsonl


def snapshot(shards, output, *, seed, recorded_root=None):
    pairs, todo = [], []
    for shard in shards:
        for name, rows in (("pairs.jsonl", pairs), ("todo.jsonl", todo)):
            rows.extend(json.loads(line) for _, line in read_jsonl(shard / name))
    if recorded_root is not None:
        for row in pairs + todo:
            row["file"] = str(Path(row["file"]).relative_to(recorded_root))
    files = sorted({row["file"] for row in pairs})
    if len(files) < 2:
        raise ValueError("At least two paired files are required for a holdout.")
    if {row["file"] for row in todo}.intersection(files):
        raise ValueError("An unresolved file also appears in the verified pairs.")
    random.Random(seed).shuffle(files)
    heldout = set(files[:max(1, len(files) // 10)])
    groups = {
        "train": [row for row in pairs if row["file"] not in heldout],
        "heldout": [row for row in pairs if row["file"] in heldout],
        "todo": todo,
    }
    output.mkdir()
    for name, rows in groups.items():
        with (output / f"{name}.jsonl").open("w", encoding="utf-8") as stream:
            for row in rows:
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    return {name: len(rows) for name, rows in groups.items()}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Snapshot pilot shards with a 10% file-grouped holdout.")
    cli.add_argument("--shards", nargs="+", required=True, type=Path)
    cli.add_argument("--output", required=True, type=Path)
    cli.add_argument("--seed", type=int, default=42)
    cli.add_argument("--recorded-root", type=Path, help="Remove the old compute-node corpus prefix from file paths.")
    args = cli.parse_args()
    print(f"Pilot snapshot {args.output}: {snapshot(args.shards, args.output, seed=args.seed, recorded_root=args.recorded_root)}")
