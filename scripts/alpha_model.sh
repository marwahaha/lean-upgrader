#!/usr/bin/env bash
# --model-cmd shim for upgrade.py: alpha_model.sh IN OUT [FROM TO]   e.g. --model-cmd 'scripts/alpha_model.sh {in} {out} {from} {to}'
# copies IN to Empire AI, runs the GPU sampler via sbatch --wait, copies candidates back to OUT.
set -euo pipefail
IN=$1 OUT=$2 FROM=${3:-v4.33.1} TO=${4:-v4.34.0}
HOST=${ALPHA_HOST:?set ALPHA_HOST=user@gpu-login-node}
TD=${ALPHA_TRAIN_DIR:-lean-migrate/train}
ADAPTER=${ALPHA_ADAPTER:-}  # empty: sampler default (R6)
GPU=""  # default: 1 RTX; ALPHA_H100=1: 2xH100 (vLLM TP=2), for when the RTX pool is full
[ "${ALPHA_H100:-0}" = 1 ] && GPU="--constraint=h100 --gres=gpu:nvidia_h100_80gb_hbm3:2 --export=ALL,FALLBACK_GPUS=2"
tag=fallback-$(date +%s)-$$
ssh -o BatchMode=yes "$HOST" "mkdir -p $TD/fallback_io"
scp -q -o BatchMode=yes "$IN" "$HOST:$TD/fallback_io/$tag.in.jsonl"
ssh -o BatchMode=yes "$HOST" "sbatch --wait --parsable --chdir=\$HOME/$TD -o \$HOME/$TD/fallback_io/$tag.log $GPU \$HOME/$TD/fallback_sample.sbatch \
  ${ADAPTER:+--adapter $ADAPTER} --from $FROM --to $TO --in fallback_io/$tag.in.jsonl --out fallback_io/$tag.out.jsonl"
scp -q -o BatchMode=yes "$HOST:$TD/fallback_io/$tag.out.jsonl" "$OUT"
