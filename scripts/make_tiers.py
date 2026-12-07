#!/usr/bin/env python3
"""Generate nested benchmark manifests from a pinned Formalpedia Git tree."""

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path


TIERS = (("1k", 1_000), ("10k", 10_000), ("100k", 100_000))
TARGETS = ("Definitions", "Theorems", "Solutions")


def corpus_paths(corpus, revision, environment):
    tree = subprocess.check_output([
        "git", "-C", str(corpus), "ls-tree", "-rz", f"{revision}:envs/{environment}",
        "--", *TARGETS,
    ])
    for entry in tree.split(b"\0"):
        if not entry:
            continue
        meta, path = entry.split(b"\t", 1)
        if meta.startswith((b"100644 blob ", b"100755 blob ")) and path.endswith(b".lean"):
            if b"\n" in path or b"\r" in path:
                raise ValueError("Lean paths cannot contain line breaks in a manifest.")
            yield path


def tier_splits(paths, seed):
    ordered = sorted(set(paths))
    if len(ordered) < TIERS[-1][1]:
        raise ValueError(f"Need at least {TIERS[-1][1]} distinct Lean files; got {len(ordered)}.")
    ordered.sort(key=lambda path: hashlib.blake2b(path, key=seed, digest_size=16).digest())
    for name, size in (*TIERS, ("full", len(ordered))):
        prefix = ordered[:size]
        dev = sorted(prefix[4::5])
        test = sorted(path for i, path in enumerate(prefix, 1) if i % 5)
        yield name, dev, test


def write_list(path, entries):
    sha256 = hashlib.sha256()
    with path.open("xb") as stream:
        for entry in entries:
            line = entry + b"\n"
            stream.write(line)
            sha256.update(line)
    return {"count": len(entries), "sha256": sha256.hexdigest()}


def write_manifests(paths, seed, public, private, revision, environment):
    summary = {
        "corpus": "https://github.com/prove2me/formalpedia",
        "revision": revision,
        "environment": f"envs/{environment}",
        "algorithm": "keyed-blake2b-128-v1",
        "tiers": {},
    }
    for name, dev, test in tier_splits(paths, seed):
        dev_name = f"{name}-dev.txt"
        dev_info = write_list((private if name == "full" else public) / dev_name, dev)
        if name != "full":
            dev_info["file"] = dev_name
        test_info = write_list(private / f"{name}-test.txt", test)
        summary["tiers"][name] = {"total": len(dev) + len(test), "dev": dev_info, "test": test_info}
    (public / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True, help="Local Formalpedia Git clone; checkout not needed")
    parser.add_argument("--revision", required=True, help="Pinned 40-character Formalpedia commit SHA")
    parser.add_argument("--environment", default="0df444a")
    parser.add_argument("--seed-file", type=Path, required=True, help="Private file containing exactly 32 random bytes")
    parser.add_argument("--public-out", type=Path, required=True, help="New directory for public manifests and commitments")
    parser.add_argument("--private-out", type=Path, required=True, help="New directory outside the contest repository")
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9a-f]{40}", args.revision) or not re.fullmatch(r"[0-9a-f]{7}", args.environment):
        parser.error("Expected a full commit SHA and a seven-character environment ID.")
    seed_path = args.seed_file.resolve()
    seed = seed_path.read_bytes()
    if len(seed) != 32:
        parser.error("Seed file must contain exactly 32 bytes.")

    public, private = args.public_out.resolve(), args.private_out.resolve()
    checkout = Path(__file__).resolve().parents[1]
    if private.is_relative_to(checkout) or seed_path.is_relative_to(checkout):
        parser.error("Keep both the seed and private output outside the contest repository.")
    if private.is_relative_to(public) or public.is_relative_to(private) or seed_path.is_relative_to(public):
        parser.error("Public manifests, private manifests, and the seed must not overlap.")
    if public.exists() or private.exists():
        parser.error("Both output directories must be new.")
    public.mkdir(parents=True)
    private.mkdir(mode=0o700, parents=True)
    summary = write_manifests(
        corpus_paths(args.corpus, args.revision, args.environment),
        seed, public, private, args.revision, args.environment,
    )
    for name, counts in summary["tiers"].items():
        print(f"{name}: {counts['total']:,} files ({counts['dev']['count']:,} dev, {counts['test']['count']:,} test)")


if __name__ == "__main__":
    main()
