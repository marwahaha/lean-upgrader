import Mathlib
open Lean
/-! Writes `name<TAB>kind<TAB>hash of type` for every constant (TYPES_OUT, default types.tsv).
Matching the old version's type hashes against the new version's finds renamed lemmas whose old
name was removed or reused with a new statement (scripts/type_successors.py). -/
/-- Leading binders as `name:kind` (x explicit, i implicit, s strict implicit, c instance). -/
partial def binders : Expr → String
  | .forallE n _ b bi =>
    let k := match bi with | .default => "x" | .implicit => "i" | .strictImplicit => "s" | .instImplicit => "c"
    s!"{n}:{k} " ++ binders b
  | _ => ""

run_cmd do
  let env ← getEnv
  let path := (← IO.getEnv "TYPES_OUT").getD "types.tsv"
  let h ← IO.FS.Handle.mk path .write
  for (n, ci) in env.constants.toList do
    if n.isInternalDetail then continue
    let k := match ci with | .thmInfo _ => "t" | .defnInfo _ => "d" | _ => "o"
    h.putStrLn s!"{n}\t{k}\t{ci.type.hash}\t{binders ci.type}"
