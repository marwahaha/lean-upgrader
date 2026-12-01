#!/usr/bin/env bash
set -euo pipefail
cd -- "${TRAIN_DIR:-${SLURM_SUBMIT_DIR:?}}"
phase="$1"
scale="$2"
shift 2
venv="${VENV:-$PWD/.venv}"
out="${OUTPUT_DIR:-$PWD/runs/$SLURM_JOB_ID/$phase}"
export WANDB_MODE=disabled TOKENIZERS_PARALLELISM=false PYTHONUNBUFFERED=1
opts=(--output-dir "$out")
if [[ "${TRAIN_DEVICE:-gpu}" == cpu ]]; then
    export OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK:-4}"
    opts+=(--cpu)
fi
if [[ "$scale" == smoke ]]; then
    opts+=(--pairs "${PAIRS:-$PWD/smoke_pairs.jsonl}" --model "${MODEL:-HuggingFaceTB/SmolLM2-135M-Instruct}"
           --steps "${STEPS:-20}" --limit 32 --val-fraction 0 --max-prompt 512 --max-completion 64)
    if [[ "$phase" == sft ]]; then
        opts+=(--learning-rate 0.001)
    fi
else
    opts+=(--model "${MODEL:-Goedel-LM/Goedel-Prover-V2-8B}")
    if [[ -n "${PAIRS:-}" ]]; then
        opts+=(--pairs "$PAIRS")
    fi
    if [[ "$phase" == rl ]]; then
        opts+=(--batch-size 1 --grad-accum 4 --num-generations 4)
    fi
fi
if [[ "$phase" == rl ]]; then
    opts+=(--verifier-queue "${REWARD_QUEUE:?Set REWARD_QUEUE to the Grace worker queue directory}")
    if [[ "${VERIFIER_MODE:-sbatch}" == overlap ]]; then
        opts+=(--verifier-timeout "${VERIFIER_TIMEOUT:-420}")
    fi
    if [[ -n "${SFT_ADAPTER:-}" ]]; then
        opts+=(--adapter "$SFT_ADAPTER")
    fi
fi
if [[ -n "${DEEPSPEED_CONFIG:-}" ]]; then
    opts+=(--deepspeed "$DEEPSPEED_CONFIG")
fi

nodes="${SLURM_JOB_NUM_NODES:-1}"
gpus="${SLURM_GPUS_ON_NODE:-0}"
if (( nodes * gpus > 1 )); then
    hostnames="$(scontrol show hostnames "$SLURM_JOB_NODELIST")"
    export MASTER_ADDR="${hostnames%%$'\n'*}"
    export MASTER_PORT="${MASTER_PORT:-$((20000 + SLURM_JOB_ID % 20000))}"
    export NPROC_PER_NODE="$gpus" NNODES="$nodes"
    srun --ntasks="$nodes" --ntasks-per-node=1 --gpu-bind=none --kill-on-bad-exit=1 \
        bash -c 'torchrun="$1"; shift; exec "$torchrun" --nnodes="$NNODES" --nproc-per-node="$NPROC_PER_NODE" --node-rank="$SLURM_NODEID" --master-addr="$MASTER_ADDR" --master-port="$MASTER_PORT" "$@"' \
        bash "$venv/bin/torchrun" "$phase.py" "${opts[@]}" "$@"
else
    exec "$venv/bin/python" -u "$phase.py" "${opts[@]}" "$@"
fi
