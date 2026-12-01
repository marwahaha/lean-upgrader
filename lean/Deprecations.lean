import Mathlib
open Lean Meta

/-! Dump every deprecated constant in the environment as JSON lines:
`{"old", "new", "since", "text", "module"}`. -/
def main : IO Unit := pure ()

run_cmd do
  let env ← getEnv
  let mut out : Array String := #[]
  for (n, _) in env.constants.toList do
    if let some e := Lean.Linter.deprecatedAttr.getParam? env n then
      let modIdx := env.getModuleIdxFor? n
      let mod := match modIdx with
        | some i => env.header.moduleNames[i.toNat]!.toString
        | none => ""
      let j := Json.mkObj [
        ("old", toJson n.toString),
        ("new", match e.newName? with | some m => toJson m.toString | none => Json.null),
        ("since", match e.since? with | some s => toJson s | none => Json.null),
        ("text", match e.text? with | some s => toJson s | none => Json.null),
        ("module", toJson mod)]
      out := out.push j.compress
  let path := (← IO.getEnv "DEPRECATIONS_OUT").getD "deprecations.jsonl"
  IO.FS.writeFile path (String.intercalate "\n" out.toList ++ "\n")
  logInfo m!"wrote {out.size} deprecations to {path}"
