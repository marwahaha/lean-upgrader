import Lean

open Lean Elab

def loadProof (root path : System.FilePath) : IO (Environment × Bool) := do
  let name ← moduleNameOfFileName path (some root)
  let ctx := Parser.mkInputContext (← IO.FS.readFile path) path.toString
  let (header, parserState, messages) ← Parser.parseHeader ctx
  let (env, messages) ← processHeader header {} messages ctx (mainModule := name)
  let (_, st) ← (Frontend.processCommands.run ⟨ctx⟩).run
    { commandState := Command.mkState env messages {}, parserState, cmdPos := parserState.pos }
  return (st.commandState.env, !st.commandState.messages.hasErrors)

unsafe def main (args : List String) : IO Unit := do
  let [root, reference, candidate, declaration] := args
    | throw (IO.userError "expected root, reference path, candidate path, declaration")
  initSearchPath (← findSysroot)
  enableInitializersExecution
  let (env, ok) ← loadProof root candidate
  let name := declaration.toName
  let some (.thmInfo theoremInfo) := env.find? name
    | IO.println "{\"statement_preserved\":null,\"axioms_ok\":false}"
  let ctx : PPContext := { env }
  let axioms ← ctx.runCoreM (collectAxioms name)
  let localProof := ok && (env.getModuleIdxFor? name).isNone
  let axiomsOk := localProof &&
    axioms.all (fun n => [`propext, `Classical.choice, `Quot.sound].contains n)
  let mut preserved : Option Bool := none
  if !reference.isEmpty then
    let (refEnv, refOk) ← loadProof root reference
    if refOk && (refEnv.getModuleIdxFor? name).isNone then
      if let some (.thmInfo refInfo) := refEnv.find? name then
        if refInfo.type.getUsedConstants.all (fun n => (refEnv.getModuleIdxFor? n).isSome) then
          preserved := some false
        if preserved.isSome && localProof &&
            refInfo.type.getUsedConstants.all (fun n => (env.getModuleIdxFor? n).isSome) &&
            refInfo.levelParams.length == theoremInfo.levelParams.length then
          let refType := refInfo.type.instantiateLevelParams refInfo.levelParams
            (theoremInfo.levelParams.map Level.param)
          preserved := some (← ctx.runMetaM (Meta.isDefEq refType theoremInfo.type))
  IO.println (Json.mkObj [("statement_preserved", toJson preserved), ("axioms_ok", toJson axiomsOk)]).compress
