import argparse
import csv
import json
import os
from pathlib import Path

from datasets import Dataset
from peft import LoraConfig
from transformers import AutoTokenizer, TrainerCallback

from data import file_key, load_pairs, read_jsonl, sft_only_files
from windows import migration_header, migration_versions

DEFAULT_MODEL = "Goedel-LM/Goedel-Prover-V2-8B"


def parser(description, learning_rate, batch_size):
    cli = argparse.ArgumentParser(description=description)
    cli.add_argument("--pairs", required=True, nargs="+", type=Path)
    cli.add_argument("--validation-pairs", nargs="+", type=Path, help="Use a separate file-grouped holdout.")
    cli.add_argument("--model", default=DEFAULT_MODEL)
    cli.add_argument("--output-dir", required=True, type=Path)
    cli.add_argument("--max-prompt", type=int, default=2048)
    cli.add_argument("--max-completion", type=int, default=1024)
    cli.add_argument("--limit", type=int)
    cli.add_argument("--val-fraction", type=float, default=0.05)
    cli.add_argument("--seed", type=int, default=42)
    cli.add_argument("--steps", type=int, default=-1)
    cli.add_argument("--epochs", type=float, default=1)
    cli.add_argument("--batch-size", type=int, default=batch_size)
    cli.add_argument("--grad-accum", type=int, default=1)
    cli.add_argument("--learning-rate", type=float, default=learning_rate)
    cli.add_argument("--eval-steps", type=int, default=50)
    cli.add_argument("--save-steps", type=int, default=100)
    cli.add_argument("--cpu", action="store_true")
    cli.add_argument("--lora", action=argparse.BooleanOptionalAction, default=True)
    cli.add_argument("--gradient-checkpointing", action=argparse.BooleanOptionalAction, default=True)
    cli.add_argument("--deepspeed")
    cli.add_argument("--resume-from-checkpoint")
    cli.add_argument("--windows", action="store_true", help="Train on diagnostic-local replacement text.")
    return cli


def load_training_data(args, *, rl=False, todo_rewrite=None, todo_verify=None):
    tokenizer = AutoTokenizer.from_pretrained(args.adapter if rl and args.adapter else args.model)
    if tokenizer.eos_token is None:
        raise ValueError("The tokenizer must define an EOS token.")
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    limits = dict(
        max_prompt=args.max_prompt,
        max_completion=args.max_completion,
        max_length=args.max_prompt + args.max_completion,
        val_fraction=0 if args.validation_pairs else args.val_fraction,
        seed=args.seed,
        limit=args.limit,
        dedupe_files=rl or not getattr(args, "keep_duplicate_pairs", False),
        val_excluded_sources=("override",),
        version_header=getattr(args, "version_header", False),
    )
    if rl:
        limits.update(reward_only=True, excluded_files=sft_only_files([*args.pairs, *(args.validation_pairs or [])]))
    if args.windows:
        limits["window_mode"] = "rl" if rl else "sft"
    signature_cap = None if rl else args.max_per_edit_signature or None
    train, val, too_long = load_pairs(args.pairs, tokenizer, max_per_edit_signature=signature_cap, **limits)
    reference = min(train, key=lambda row: len(row["before"])) if args.windows and rl else train[0]
    if rl and args.todo:
        train, val, too_long = load_pairs(args.todo, tokenizer, source_root=args.source_root, todo_rewrite=todo_rewrite,
                                         todo_verify=todo_verify, **limits)
    if args.validation_pairs:
        val, _, val_too_long = load_pairs(args.validation_pairs, tokenizer, excluded_sources=("override",),
                                          **{**limits, "limit": None})
        if {file_key(row["file"]) for row in train}.intersection(file_key(row["file"]) for row in val):
            raise ValueError("Training and validation files overlap.")
        too_long += val_too_long
    if not rl and (extra_paths := getattr(args, "weighted_extra_pairs", None)):
        extra, _, extra_too_long = load_pairs(extra_paths, tokenizer,
                                             **{**limits, "dedupe_files": False, "val_fraction": 0, "limit": None})
        base_files = {file_key(row["file"]) for row in (*train, *val)}
        if base_files.intersection(file_key(row["file"]) for row in extra):
            raise ValueError("Weighted extra pairs overlap the base training or validation files.")
        train.extend(extra)
        too_long += extra_too_long
    if not rl and (window_paths := getattr(args, "extra_window_jsonl", None)):
        if not args.windows or not args.validation_pairs:
            raise ValueError("Prepared SFT windows require windowed training and a separate holdout.")
        base_files = {file_key(row["file"]) for row in (*train, *val)}
        for path in window_paths:
            for line_no, line in read_jsonl(path):
                row = json.loads(line)
                if not all(isinstance(row.get(k), str) and row[k] for k in ("file", "prompt")) \
                        or not isinstance(row.get("completion"), str) or not isinstance(row.get("sft_only"), bool):
                    raise ValueError(f"{path}:{line_no}: invalid prepared SFT window")
                if file_key(row["file"]) in base_files:
                    raise ValueError(f"{path}:{line_no}: prepared SFT window overlaps base or holdout")
                versions = migration_versions(row)
                header = migration_header(versions["from"], versions["to"])
                if row["prompt"].startswith(header) != limits["version_header"]:
                    raise ValueError(f"{path}:{line_no}: prepared SFT window and --version-header disagree")
                train.append({**{k: row[k] for k in ("file", "prompt", "completion", "source", "sft_only")}, **versions})
    if os.environ.get("RANK", "0") == "0":
        print(f"Pairs: train={len(train)} validation={len(val)} over_token_budget={too_long}", flush=True)

    def dataset(rows):
        if rl:
            keys = ("prompt", "before", "file", "source")
            if args.windows:
                keys += ("window_start", "window_end", "repair_source")
            rows = [{key: row[key] for key in keys} for row in rows]
        else:
            rows = [{key: row[key] for key in ("prompt", "completion", "source", "sft_only", "from", "to")}
                    for row in rows]
        return Dataset.from_list(rows) if rows else None

    return tokenizer, dataset(train), dataset(val), reference


def training_options(args, evaluation, *, use_reentrant=False):
    return dict(
        output_dir=str(args.output_dir),
        seed=args.seed,
        max_steps=args.steps,
        num_train_epochs=args.epochs,
        per_device_train_batch_size=args.batch_size,
        per_device_eval_batch_size=args.batch_size,
        gradient_accumulation_steps=args.grad_accum,
        gradient_checkpointing=args.gradient_checkpointing,
        gradient_checkpointing_kwargs={"use_reentrant": use_reentrant},
        ddp_find_unused_parameters=False if use_reentrant and args.gradient_checkpointing else None,
        learning_rate=args.learning_rate,
        use_cpu=args.cpu,
        bf16=not args.cpu,
        deepspeed=args.deepspeed,
        eval_strategy="steps" if evaluation else "no",
        eval_steps=args.eval_steps,
        save_strategy="steps",
        save_steps=args.save_steps,
        save_total_limit=2,
        logging_steps=1,
        logging_first_step=True,
        disable_tqdm=True,
        report_to=[],
    )


def lora_config(enabled):
    if enabled:
        return LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, target_modules="all-linear", task_type="CAUSAL_LM")
    return None


class RewardCSV(TrainerCallback):
    def on_log(self, args, state, control, logs=None, **kwargs):
        if not state.is_world_process_zero or not logs:
            return
        mode = "eval" if "eval_reward" in logs else "train"
        prefix = "eval_" if mode == "eval" else ""
        reward = logs.get(prefix + "reward")
        if reward is None:
            return
        path = Path(args.output_dir) / "rewards.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        fields = ("step", "split", "reward", "reward_std", "frac_reward_zero_std")
        with path.open("a", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            if stream.tell() == 0:
                writer.writerow(fields)
            writer.writerow([state.global_step, mode, reward, *(logs.get(prefix + key) for key in fields[3:])])
