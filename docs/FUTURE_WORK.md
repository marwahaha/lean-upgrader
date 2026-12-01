# Future work and ideas

## Next version pairs
1. **v4.34.0 → v4.34.1.** Build both workspaces (`env/setup_env.sh ROOT CORPUS_SRC v4.34.0 v4.34.1`), mine the Mathlib deprecations and renames into `rules/v4.34.0-v4.34.1/`, and run `scripts/upgrade.py --from v4.34.0 --to v4.34.1`. See [ADDING_A_VERSION.md](ADDING_A_VERSION.md).
2. **Chain pairs.** `upgrade.py` runs one pair at a time. A driver should run vA→vB→vC, verifying at each step, so a file can jump several releases.
3. **Rule mining per pair.** Generate rename and argument-order rules automatically by diffing declaration signatures between the two Mathlib versions, then promote a rule only when it fixes corpus files and breaks none (the A/B check used for every rule here).

## Model

- **Bigger local teachers.** Goedel-Prover-V2-8B stays the student: it is cheap to sample and fine-tune, and was trained on Lean. Larger open models (Qwen3-Coder-480B, DeepSeek-V3, Kimi K2) are too large to serve at migration scale, but they can serve locally as teachers on the hardest residual files. Their compiler-verified, statement-preserving repairs become SFT data for the student. A head-to-head comparison of these teachers on a fixed set of hard files is in progress.
- **Expert iteration loop.** Every `upgrade.py` run with `--all-candidates` produces verified wins. Audit them for statement, declaration and forbidden-construct changes, then fold them into the next SFT round automatically.
- **Verifier-reward RL.** GRPO with the Lean compile reward is running, but its partial-credit rewards have not yet produced clean fixes. Next steps are curriculum ordering (fewest errors first), larger k, and longer runs.
- **Multi-version model.** Training rows carry `from`/`to`. Starting with v4.34.0 → v4.34.1, train with `--version-header` so a single adapter covers every pair. Reuse the rules-first harvest per pair, so each new pair starts from verified data.
- **Longer files.** Prompts are capped at 4,096 tokens per diagnostic window. Better window selection for long files, or a longer-context student, would cover the files the sampler skips today.
- **Evaluation.** Keep scoring model gains only on files the current rules-only baseline fails. Re-pin the baseline after each rule change.

## Rules and fixers
1. **Argument-shape guards.** Rules that insert a new hypothesis should skip calls that already pass one (`skip_if`), as `eLpNorm_mono_ae_real` does.
2. **More compiler-error fixers.** Common remaining patterns: new `AEStronglyMeasurable`/`MeasurableSet` hypotheses, implicit↔explicit changes, and `Std.Total`-style type-class signature changes.
3. **Heartbeat timeouts.** A few files time out on 4.34 even at 4× the heartbeat limit. They need profiling, not rules.

## Measurement
1. **Whole-corpus score per pair:** clean files / relevant source files, split into unchanged, rules, fixers, overrides, model, model-needed, dependency-blocked and remaining errors.
2. **Statement changes** (a new hypothesis that's filled in automatically) are tracked apart from proof-only fixes, and need review before they're accepted upstream.
