import argparse
import json
import math
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

from expert_iter import SAMPLE_K, SAMPLE_TEMPERATURE, ResidualSamplingSkipped, read_rows, sample_residual
from windows import FROM_VERSION, TO_VERSION, migration_versions


def log_skip(module, reason):
    print(json.dumps({"module": module, "reason": reason}, ensure_ascii=False), file=sys.stderr, flush=True)


def sample_file(input_path, output_path, llm, tokenizer, sampling_params, lora, *, k, temperature,
                from_version=FROM_VERSION, to_version=TO_VERSION, version_header=False):
    if input_path.resolve() == output_path.resolve():
        raise ValueError("--in and --out must be different files")
    seen = set()
    versions = migration_versions({"from": from_version, "to": to_version})
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=output_path.parent, delete=False) as stream:
        pending = Path(stream.name)
        try:
            for index, row in enumerate(read_rows(input_path)):
                module = row["module"]
                if not isinstance(module, str) or not module.strip():
                    raise ValueError(f"Invalid module: {module!r}")
                if module in seen:
                    log_skip(module, "duplicate_module")
                    continue
                seen.add(module)
                source, errors = row["after"], row["errors"]
                if not isinstance(source, str) or not isinstance(errors, (str, list)):
                    raise ValueError(f"{module}: expected rules-applied text and compiler diagnostics")
                try:
                    candidates = sample_residual(source, errors, llm, tokenizer, sampling_params, lora,
                                                 k=k, temperature=temperature, seed=42 + index,
                                                 from_version=versions["from"], to_version=versions["to"],
                                                 version_header=version_header)
                except ResidualSamplingSkipped as exc:
                    log_skip(module, str(exc))
                    continue
                for i, text in enumerate(candidates):
                    stream.write(json.dumps({"module": module, "candidate_idx": i, "text": text, **versions},
                                            ensure_ascii=False) + "\n")
            stream.close()
            pending.replace(output_path)
        finally:
            pending.unlink(missing_ok=True)


def main():
    cli = argparse.ArgumentParser(description="Sample Lean repairs for rules-applied files with compiler diagnostics.")
    cli.add_argument("--in", dest="input_path", type=Path, required=True)
    cli.add_argument("--out", dest="output_path", type=Path, required=True)
    cli.add_argument("--adapter", default="runs/232038/sft")
    cli.add_argument("--model", default="Goedel-LM/Goedel-Prover-V2-8B")
    cli.add_argument("--k", type=int, default=SAMPLE_K)
    cli.add_argument("--temperature", type=float, default=SAMPLE_TEMPERATURE)
    cli.add_argument("--tensor-parallel-size", type=int, choices=(1, 2), default=1)
    cli.add_argument("--from", dest="from_version", default=FROM_VERSION)
    cli.add_argument("--to", dest="to_version", default=TO_VERSION)
    cli.add_argument("--version-header", action="store_true", help="Prefix prompts with the Lean/Mathlib version pair.")
    args = cli.parse_args()
    if args.k < 1 or not math.isfinite(args.temperature) or args.temperature <= 0:
        cli.error("--k and --temperature must be positive")
    try:
        versions = migration_versions({"from": args.from_version, "to": args.to_version})
    except ValueError as exc:
        cli.error(str(exc))

    from vllm import LLM, SamplingParams
    from vllm.lora.request import LoRARequest

    llm = LLM(model=args.model, dtype="bfloat16", max_model_len=8192, enable_lora=True,
              tensor_parallel_size=args.tensor_parallel_size)
    sample_file(args.input_path, args.output_path, llm, llm.get_tokenizer(), SamplingParams,
                LoRARequest("fallback", 1, args.adapter), k=args.k, temperature=args.temperature,
                from_version=versions["from"], to_version=versions["to"], version_header=args.version_header)


if __name__ == "__main__":
    main()
