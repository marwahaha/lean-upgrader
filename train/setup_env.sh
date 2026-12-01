#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

"${PYTHON:-/usr/bin/python3}" -m venv "${VENV:-.venv}"
python="${VENV:-.venv}/bin/python"
"$python" -m pip install --index-url "${TORCH_INDEX_URL:-https://download.pytorch.org/whl/cu128}" 'torch==2.8.0'
"$python" -m pip install 'trl==0.22.2' 'transformers==4.56.2' 'accelerate==1.10.1' 'peft==0.17.1' 'datasets==4.1.1'
if [[ "${INSTALL_DEEPSPEED:-0}" == 1 ]]; then
    "$python" -m pip install 'deepspeed==0.17.6'
fi
"$python" -m pip check
