import argparse
import hashlib
import io
import json
import re
import shutil
import subprocess
import tarfile
from pathlib import Path

from data import file_key, is_sft_only, load_pairs, module_path, read_jsonl


def module_key(row):
    return file_key(row.get("file", row.get("module")))


def snapshot(pilot, migration_pairs, migration_todo, output, hard_eval_modules=()):
    if not migration_pairs.is_file():
        raise FileNotFoundError(migration_pairs)
    eval_modules = {module_key(json.loads(line)) for name in ("heldout", "todo")
                    for _, line in read_jsonl(pilot / f"{name}.jsonl")}
    eval_modules.update(hard_eval_modules)
    seen = eval_modules.copy()
    override_modules = set()
    for _, line in read_jsonl(migration_pairs):
        row = json.loads(line)
        if "override" in (row.get("source") or "").split("+") and not is_sft_only(row):
            override_modules.add(module_key(row))
    declaration_removals = set()
    output.mkdir()
    counts = {}
    for name, path in (("pilot", pilot / "train.jsonl"), ("dag", migration_pairs)):
        count = 0
        with (output / f"{name}.jsonl").open("w", encoding="utf-8") as stream:
            for _, line in read_jsonl(path):
                row = json.loads(line)
                key = module_key(row)
                if is_sft_only(row):
                    declaration_removals.add(key)
                    continue
                if key in seen or (name == "pilot" and key in override_modules):
                    continue
                stream.write(line.rstrip("\n") + "\n")
                seen.add(key)
                count += 1
        counts[name] = count
    counts["rl_todo"] = 0
    blocked_rl = eval_modules | declaration_removals
    with (output / "rl-todo.jsonl").open("w", encoding="utf-8") as stream:
        for _, line in read_jsonl(migration_todo):
            row = json.loads(line)
            if module_key(row) not in blocked_rl and not is_sft_only(row):
                stream.write(line.rstrip("\n") + "\n")
                counts["rl_todo"] += 1
    return counts


def stage_rl_sources(todo, corpus, output):
    prefix = Path("envs/0df444a")
    sources = {str(prefix / module_path(module_key(json.loads(line)))) for _, line in read_jsonl(todo)}
    revision = subprocess.check_output(["git", "-C", str(corpus), "rev-parse", "HEAD"], text=True).strip()
    archived = subprocess.check_output(["git", "-C", str(corpus), "archive", revision, "--", *sorted(sources)])
    extracted = set()
    output.mkdir()
    with tarfile.open(fileobj=io.BytesIO(archived)) as archive:
        for item in archive:
            if item.name in sources and item.isfile():
                path = output / Path(item.name).relative_to(prefix)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(archive.extractfile(item).read())
                extracted.add(item.name)
    if sources != extracted:
        raise ValueError(f"Missing {len(sources - extracted)} original Lean files in corpus {revision}")
    return len(extracted), revision


IMPORT = re.compile(r"^[ \t]*(?:(?:public|private|meta)[ \t]+)*import[ \t]+([^\n]*)", re.MULTILINE)


def hard_eval_split(todo, sources, *, excluded_modules=(), overrides=None, fraction=0.2):
    rows = {}
    for _, line in read_jsonl(todo):
        row = json.loads(line)
        if not is_sft_only(row):
            rows[module_key(row)] = row
    eligible = []
    for module in rows:
        if module in excluded_modules or (overrides is not None and (overrides / module_path(module)).is_file()):
            continue
        source = (sources / module_path(module)).read_text(encoding="utf-8")
        imports = [name for line in IMPORT.findall(source) for name in line.partition("--")[0].split()]
        if imports and all(name == "Mathlib" or name.startswith("Mathlib.") for name in imports):
            eligible.append(module)
    eligible.sort(key=lambda module: hashlib.sha256(module.encode("utf-8")).hexdigest())
    count = min(len(eligible), max(1, round(fraction * len(rows))))
    return [rows[module] for module in eligible[:count]], len(eligible)


def stage_hard_eval(todo, corpus, pilot, output, excluded_modules=(), overrides=None):
    output.mkdir()
    total, revision = stage_rl_sources(todo, corpus, output / "sources")
    rows, eligible = hard_eval_split(todo, output / "sources", excluded_modules=excluded_modules, overrides=overrides)
    if not rows:
        raise ValueError("No Mathlib-only unresolved modules for hard evaluation.")
    with (output / "todo.jsonl").open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    shutil.copyfile(pilot / "heldout.jsonl", output / "heldout.jsonl")
    modules = {module_key(row) for row in rows}
    manifest = {"pending": total, "mathlib_only": eligible, "hard_eval": len(modules), "revision": revision,
                "rules_baseline": {"pass@1": 0.0, "pass@4": 0.0}}
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print("Hard evaluation split:", json.dumps(manifest), flush=True)
    return modules


def main():
    parser = argparse.ArgumentParser(description="Snapshot merged migration pairs and audit windowed SFT coverage.")
    parser.add_argument("--pilot", required=True, type=Path)
    parser.add_argument("--migration-pairs", required=True, type=Path)
    parser.add_argument("--migration-todo", required=True, type=Path)
    parser.add_argument("--corpus", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--model", default="Goedel-LM/Goedel-Prover-V2-8B")
    parser.add_argument("--cap", type=int, default=64)
    hard_eval = parser.add_mutually_exclusive_group()
    hard_eval.add_argument("--hard-eval-output", type=Path)
    hard_eval.add_argument("--hard-eval-input", type=Path, help="An existing hard-eval todo.jsonl to keep held out.")
    parser.add_argument("--hard-eval-excluded-pairs", nargs="+", type=Path, default=())
    parser.add_argument("--hard-eval-overrides", type=Path)
    args = parser.parse_args()
    excluded = {module_key(json.loads(line)) for path in args.hard_eval_excluded_pairs for _, line in read_jsonl(path)}
    hard_modules = set()
    if args.hard_eval_output:
        hard_modules = stage_hard_eval(args.migration_todo, args.corpus, args.pilot, args.hard_eval_output,
                                       excluded_modules=excluded, overrides=args.hard_eval_overrides)
    elif args.hard_eval_input:
        hard_modules = {module_key(json.loads(line)) for _, line in read_jsonl(args.hard_eval_input)}
    modules = snapshot(args.pilot, args.migration_pairs, args.migration_todo, args.output, hard_modules)
    print(f"Snapshot {args.output} from {args.migration_pairs}: {modules}", flush=True)
    count, revision = stage_rl_sources(args.output / "rl-todo.jsonl", args.corpus, args.output / "rl-sources")
    print(f"Staged {count} original GRPO sources from corpus {revision}", flush=True)

    from transformers import AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(args.model, local_files_only=True)
    input_counts = {}
    paths = [args.output / f"{name}.jsonl" for name in ("pilot", "dag")]
    _, _, rejected = load_pairs(paths, tokenizer, max_prompt=4096, max_completion=4096, max_length=8192,
                                val_fraction=0, seed=42, dedupe_files=True, window_mode="sft",
                                max_per_edit_signature=args.cap, input_counts=input_counts)
    counts = {path.stem: input_counts.get(path.resolve(), {"eligible": 0, "train": 0}) for path in paths}
    manifest = {"migration_pairs": str(args.migration_pairs.resolve()),
                "migration_todo": str(args.migration_todo.resolve()), "modules": modules, "windows": counts, "cap": args.cap,
                "modules_without_usable_windows": rejected}
    (args.output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest), flush=True)


if __name__ == "__main__":
    main()
