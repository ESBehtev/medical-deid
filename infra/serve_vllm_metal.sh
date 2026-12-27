#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
server="artifacts/tooling/vllm-metal/bin/vllm"
model="artifacts/models/Qwen3.5-4B-MLX-4bit"
if [ ! -x "$server" ] || [ ! -s "$model/model.safetensors" ]; then
    echo "Run make vllm-setup first." >&2
    exit 1
fi
export HF_HUB_OFFLINE=1 VLLM_NO_USAGE_STATS=1 DO_NOT_TRACK=1
export TOKENIZERS_PARALLELISM=false
exec "$server" serve "$model" --served-model-name qwen3.5-4b-mlx-4bit \
    --host 127.0.0.1 --port 18088 --max-model-len 6144 --max-num-seqs 1 \
    --gpu-memory-utilization 0.40 --limit-mm-per-prompt '{"image":1,"video":0}' \
    --disable-uvicorn-access-log
