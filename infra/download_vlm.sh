#!/bin/sh
# Only tokenizer, processor, model configuration and weights, at a fixed revision.
set -eu
cd "$(dirname "$0")/.."
dir=artifacts/models/Qwen3.5-4B-MLX-4bit
revision=32f3e8ecf65426fc3306969496342d504bfa13f3
url="https://huggingface.co/mlx-community/Qwen3.5-4B-MLX-4bit/resolve/$revision"
mkdir -p "$dir"
cd "$dir"
for file in model.safetensors chat_template.jinja config.json model.safetensors.index.json \
            preprocessor_config.json processor_config.json tokenizer.json \
            tokenizer_config.json video_preprocessor_config.json vocab.json; do
    if [ ! -s "$file" ]; then
        echo "Downloading $file"
        curl --fail --location --silent --show-error --retry 4 --connect-timeout 20 \
            --speed-time 90 --speed-limit 2048 -C - "$url/$file" -o "$file.part"
        if [ "$file" = model.safetensors ]; then
            echo "5fb9acd0246866381cf8c5c354c6db1019f6498eec4ccb4f5edcc71ffeacb2db  $file.part" | shasum -a 256 -c -
        fi
        mv "$file.part" "$file"
    fi
done
echo '5fb9acd0246866381cf8c5c354c6db1019f6498eec4ccb4f5edcc71ffeacb2db  model.safetensors' | shasum -a 256 -c -
