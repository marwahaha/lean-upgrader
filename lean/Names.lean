import Mathlib
open Lean
run_cmd do
  let env ← getEnv
  let path := (← IO.getEnv "NAMES_OUT").getD "names.txt"
  let h ← IO.FS.Handle.mk path .write
  let mut k : Nat := 0
  for (n, _) in env.constants.toList do
    if !n.isInternalDetail then
      h.putStrLn n.toString
      k := k + 1
  logInfo m!"wrote {k} names"
