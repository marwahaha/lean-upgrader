#!/usr/bin/env bash
# upgrade.py --model-cmd hook that replays an already-sampled candidates file: replay_model.sh <alpha out path> {in} {out}
set -euo pipefail
SRC=$1; IN=$2; OUT=$3
HOST=${ALPHA_HOST:?set ALPHA_HOST=user@gpu-login-node}
scp -q -o BatchMode=yes "$HOST:$SRC" "$OUT"
