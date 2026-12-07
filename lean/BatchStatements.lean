import Lean

open Lean Elab

abbrev ImportKey := Bool × Array Import
abbrev ImportCache := Option (ImportKey × Environment)

def checkStatement (root fileName : System.FilePath) (cache : ImportCache) :
    IO (Json × ImportCache) := do
  let name ← moduleNameOfFileName fileName (some root)
  let ctx := Parser.mkInputContext (← IO.FS.readFile fileName) fileName.toString
  let (header, parserState, messages) ← Parser.parseHeader ctx
  let (messages, cache) ← if messages.hasErrors then pure (messages, cache) else do
    let key := (HeaderSyntax.isModule header, HeaderSyntax.imports header)
    let (env, messages, cache) ← match cache with
      | some (oldKey, env) =>
        if oldKey == key then
          let messages := checkModuleNamePortability name ctx (HeaderSyntax.startPos header) messages
          pure (env.setMainModule name, messages, cache)
        else
          let (env, messages) ← processHeader header {} messages ctx (mainModule := name)
          pure (env, messages, if messages.hasErrors then none else some (key, env))
      | none =>
        let (env, messages) ← processHeader header {} messages ctx (mainModule := name)
        pure (env, messages, if messages.hasErrors then none else some (key, env))
    if messages.hasErrors then pure (messages, cache) else do
      let (_, st) ← (Frontend.processCommands.run ⟨ctx⟩).run
        { commandState := Command.mkState env messages {}, parserState, cmdPos := parserState.pos }
      pure (st.commandState.messages, cache)
  let mut errors : Array String := #[]
  for msg in messages.toArray do
    if msg.severity == .error then
      errors := errors.push s!"{msg.pos.line}:{msg.pos.column}: {← msg.data.toString}"
  let status : String := if errors.isEmpty then "ok" else "error"
  let result := Json.mkObj [("module", toJson name.toString), ("status", toJson status),
    ("errors", toJson errors)]
  return (result, cache)

unsafe def main (args : List String) : IO Unit := do
  let [root, manifest] := args | throw (IO.userError "expected source root and path list")
  initSearchPath (← findSysroot)
  enableInitializersExecution
  let mut cache := none
  let stdout ← IO.getStdout
  for file in (← IO.FS.lines manifest) do
    let (result, next) ← checkStatement root file cache
    stdout.putStrLn result.compress
    stdout.flush
    cache := next
