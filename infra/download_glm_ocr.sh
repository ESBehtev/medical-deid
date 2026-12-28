#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
dir=artifacts/models/GLM-OCR-4bit
revision=97f587506984cc92fa69b2694b4128e53db6b081
url="https://huggingface.co/mlx-community/GLM-OCR-4bit/resolve/$revision"
mkdir -p "$dir"
cd "$dir"
for file in model.safetensors chat_template.jinja config.json generation_config.json model.safetensors.index.json preprocessor_config.json processor_config.json tokenizer.json tokenizer_config.json; do
    if [ ! -s "$file" ]; then
        echo "Downloading $file"
        curl -fsSL --retry 3 --connect-timeout 20 -C - "$url/$file" -o "$file.part"
        mv "$file.part" "$file"
    fi
done
echo '089e0339fcbc0fbf2225c3bd1cd94c6b4d49fdb3b1adfbb35ea22eb60b2afc95  model.safetensors' | shasum -a 256 -c -
