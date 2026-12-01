# Training and sampling

The migrator runs rules first. For files that still fail, a local model proposes repairs from the rules-applied source and the target compiler's diagnostics. The migrator stitches the replacement windows into full files and checks candidates with the target Lean compiler. Sampling alone does not verify a repair.

**Data and SFT.** We train Goedel-Prover-V2-8B with LoRA and completion-only loss on diagnostic-local replacement windows. Sources include compiler-verified hand and blocker-root fixes, statement-change pairs (SFT only), migration harvests and re-harvests, synthetic pairs, and verified teacher, expert, and fallback repairs. Filtered Mathlib history provides a separate SFT-only source; it is not evidence of a clean compile on the target toolchain. The curated R10 recipe used a 1× frozen R1 base, 3× hand/root/statement windows, 2× audited model repairs, 0.5× capped harvests, and 0.25× synthetic windows. Evaluation modules are held out by file. GRPO continues training on unresolved files using a Lean compiler reward with preservation and forbidden-construct checks.

**Versions and evaluation.** Pairs and rendered windows carry `from` and `to`; old rows default to `v4.33.1` → `v4.34.0`. For a new run, pass `--version-header` both when staging windows and when running `sft.py`, then use the same flag when sampling with that adapter. Leave it off for the existing R6/R9/R10 adapters. For the 4.33.1 → 4.34.0 experiment, report compiler-verified pass@1 and pass@4 on hard84 and on the 39 files that failed the pinned no-override rules baseline (MD5 `6279e5069e01a6268cac258f1a57753a`).

**Sampling.** The tested R6 adapter is `runs/232038/sft` in the original deployment; point `--adapter` at your local copy. Input JSONL contains `{module, after, errors}`; output contains `{module, candidate_idx, text, from, to}`. Defaults are eight candidates and temperature 0.7.

```bash
python fallback_sample.py --adapter /path/to/local/adapter \
  --from v4.33.1 --to v4.34.0 --in rows.jsonl --out candidates.jsonl
```

With a configured Slurm deployment, run from the training directory. On a site with the matching H100 resource names and an `upgrade.py` that exposes the version placeholders, the blocking model hook is:

```bash
--model-cmd 'sbatch --wait --constraint=h100 --gres=gpu:nvidia_h100_80gb_hbm3:2 --export=ALL,FALLBACK_GPUS=2 fallback_sample.sbatch --from "{from}" --to "{to}" --in "{in}" --out "{out}"'
```
