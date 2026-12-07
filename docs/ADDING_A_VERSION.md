# Adding a new version pair (e.g. v4.34.0 -> v4.34.1)

1. **Workspaces.** `env/setup_env.sh ROOT CORPUS_SRC vA vB` builds one Lake workspace per version with
   prebuilt Mathlib. On Slurm, use `cluster/setup_env.sbatch`.
2. **Dump names and deprecations** from each workspace, using absolute paths to the
   checkout and a shared scratch directory:

   ```sh
   DEPRECATIONS_OUT="$DUMPS/deprecations-$VERSION.jsonl" lake env lean "$REPO/lean/Deprecations.lean"
   NAMES_OUT="$DUMPS/names-$VERSION.txt" lake env lean "$REPO/lean/Names.lean"
   TYPES_OUT="$DUMPS/types-$VERSION.tsv" lake env lean "$REPO/lean/Types.lean"
   ```

3. **Build the rule set** from the checkout:

   ```sh
   OUT="rules/$OLD-$NEW"
   python3 scripts/build_rules.py --old "$OLD" --new "$NEW" --notes "$DUMPS" --out "$OUT"
   python3 scripts/import_closure.py graph "$ENVS/$OLD" "$OUT/imports-$OLD.json"
   python3 scripts/import_closure.py graph "$ENVS/$NEW" "$OUT/imports-$NEW.json"
   LC_ALL=C sort "$DUMPS/names-$NEW.txt" | gzip -n > "$OUT/names-new.txt.gz"
   python3 scripts/binder_changes.py "$DUMPS/types-$OLD.tsv" "$DUMPS/types-$NEW.tsv" > "$OUT/binder_changes.jsonl"
   ```

   `build_rules.py` writes `renames.jsonl`, `removed.txt` and `modules.jsonl`. To
   populate module renames, put the old and new source paths from Mathlib's
   `git diff -M` in `$DUMPS/module-renames.txt` (one pair per line) before running it.
   `versions.json` (`{"from": "vA", "to": "vB"}`) is optional for a directory named
   after the pair. A declaration-to-module index (`decl2mod-$NEW.tsv.gz`) and
   `scripts/removal_hints.py` output are optional.
4. **Read the release notes** (Lean and Mathlib) and add hand rules to `arg_rules.jsonl` for API changes
   the generators can't see, such as new explicit arguments or reordered parameters.
5. **Baseline:** See [Cross-version evaluation](EVAL_PAIRS.md) for the held-out
   unchanged and rules baselines. Then run
   `scripts/upgrade.py --from vA --to vB ...` on a sample, read `failing.jsonl`, and turn repeated
   error patterns into rules or fixers. Add a rule only when it makes nothing worse on every corpus
   file that uses the changed name.
6. **Model:** pass `--model-cmd '<sampler> --from {from} --to {to} --in {in} --out {out}'`. The same
   adapter can be used across pairs. Fine-tune on the new pair's verified pairs when there are enough.
