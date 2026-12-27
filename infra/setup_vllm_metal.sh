#!/bin/sh
# Separate environment for Apple Silicon. Keep the application lock independent.
set -eu
cd "$(dirname "$0")/.."
if [ "$(uname -sm)" != "Darwin arm64" ]; then
    echo "Expected macOS on Apple Silicon." >&2
    exit 1
fi
root="$PWD/artifacts/tooling"
uv="${UV:-$root/uv}"
if ! command -v "$uv" >/dev/null 2>&1; then uv=uv; fi
export UV_CACHE_DIR="${UV_CACHE_DIR:-$root/cache}"
envdir="$root/vllm-metal"
if [ ! -x "$envdir/bin/python" ]; then
    "$uv" venv --python 3.12 "$envdir"
fi
py="$envdir/bin/python"
version=0.35.0
core="https://github.com/vllm-project/vllm/releases/download/v$version/vllm-$version%2Bcpu-cp38-abi3-macosx_11_0_arm64.whl"
plugin="https://github.com/vllm-project/vllm-metal/releases/download/v$version/vllm_metal-$version-cp312-cp312-macosx_15_0_arm64.whl"
core_hash=31e7b8ca7809374be4040c48911f433a8e8a1a27909e7f96231585a0388653c7
plugin_hash=71ae9c25f49e533e223bd4e1a7abababe79c968ec80389b7acd899ea66e352dc
wheels="$root/vllm-wheels"
mkdir -p "$wheels"
fetch_wheel() {
    url=$1
    file=$2
    expected=$3
    if [ ! -s "$file" ]; then
        curl -fsSL --retry 4 --connect-timeout 20 "$url" -o "$file.part"
        echo "$expected  $file.part" | shasum -a 256 -c -
        mv "$file.part" "$file"
    else
        echo "$expected  $file" | shasum -a 256 -c -
    fi
}
core_file="$wheels/vllm-$version+cpu-cp38-abi3-macosx_11_0_arm64.whl"
plugin_file="$wheels/${plugin##*/}"
fetch_wheel "$core" "$core_file" "$core_hash"
fetch_wheel "$plugin" "$plugin_file" "$plugin_hash"
# Use vLLM core's stable Torch dependency with the MLX runner.
"$uv" pip install --python "$py" --find-links "$wheels" \
    -r infra/vllm-metal-requirements.txt "$core_file" "$plugin_file"
"$uv" pip check --python "$py"
"$py" -c 'from importlib.metadata import version;print("vLLM", version("vllm"), "Metal", version("vllm-metal"))'
