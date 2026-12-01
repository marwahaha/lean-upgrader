#!/usr/bin/env bash
# Create one Lake workspace per Lean/Mathlib version, with prebuilt Mathlib oleans.
#
#   env/setup_env.sh <root> <corpus-src-for-v4.33.1> [versions...]
#
# Layout produced:
#   <root>/<version>/lakefile.toml   requires mathlib@<version>; lean_libs Definitions/Theorems/Solutions
#   <root>/<version>/src  ->         corpus tree for that version (Definitions/, Theorems/, Solutions/)
#
# The v4.33.1 src points at the original corpus (e.g. formalpedia/envs/0df444a);
# other versions get an empty <root>/corpus-<version> that the migrator fills.
# ELAN_HOME may be set per architecture when $HOME is shared across x86_64/aarch64.
set -euo pipefail
ROOT=${1:?root dir}; SRC33=${2:?v4.33.1 corpus dir}; shift 2
VERSIONS=${*:-v4.33.1 v4.34.0}
export ELAN_HOME=${ELAN_HOME:-$HOME/.elan}
export PATH=$ELAN_HOME/bin:$PATH

if ! command -v elan >/dev/null; then
  curl -sSfL https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh -o /tmp/elan-init.$$.sh
  sh /tmp/elan-init.$$.sh -y --no-modify-path --default-toolchain none
  rm -f /tmp/elan-init.$$.sh
fi

for v in $VERSIONS; do
  d=$ROOT/$v; mkdir -p "$d"
  if [ "$v" = v4.33.1 ]; then src=$SRC33; else src=$ROOT/corpus-$v; mkdir -p "$src"/{Definitions,Theorems,Solutions}; fi
  ln -sfn "$(realpath -m "$src")" "$d/src"
  echo "leanprover/lean4:$v" > "$d/lean-toolchain"
  cat > "$d/lakefile.toml" <<TOML
name = "env"
defaultTargets = []

[[require]]
name = "mathlib"
git = "https://github.com/leanprover-community/mathlib4"
rev = "$v"

[[lean_lib]]
name = "Definitions"
srcDir = "src"
globs = ["Definitions.+"]

[[lean_lib]]
name = "Theorems"
srcDir = "src"
globs = ["Theorems.+"]

[[lean_lib]]
name = "Solutions"
srcDir = "src"
globs = ["Solutions.+"]
TOML
  elan toolchain install "leanprover/lean4:$v"
done

# Run sequentially: two concurrent `cache get` runs share ~/.cache/mathlib and can
# report success without unpacking into the second workspace.
for v in $VERSIONS; do
  ( cd "$ROOT/$v" && lake update && lake exe cache get! )
  test -f "$ROOT/$v/.lake/packages/mathlib/.lake/build/lib/lean/Mathlib.olean" \
    || { echo "Mathlib oleans missing for $v" >&2; exit 1; }
done
echo "envs ready under $ROOT: $VERSIONS"
