#!/bin/sh
set -eu
release=${DEID_RELEASE:-h1-20261206}
python=${PYTHON:-.venv/bin/python}
"$python" -c 'from pathlib import Path; import sys; from modeling.release import verify; verify(Path(sys.argv[1]))' "artifacts/releases/$release"
docker build --build-arg DEID_WITH_NER=1 -f backend/Dockerfile -t medical-deid-api:base .
bundle=$(mktemp -d)
trap 'rm -rf "$bundle"' EXIT
cp -R "artifacts/releases/$release" "$bundle/release"
cp artifacts/ocr/ppocrv6-tiny-cyrillic.onnx "$bundle/ppocr.onnx"
cat > "$bundle/Dockerfile" <<'DOCKER'
FROM medical-deid-api:base
COPY release /models/release
COPY ppocr.onnx /models/ppocr.onnx
DOCKER
docker build -t medical-deid-api:k8s "$bundle"
docker build -f frontend/Dockerfile -t medical-deid-frontend:k8s .
./artifacts/tooling/kind load docker-image --name medical-deid medical-deid-api:k8s medical-deid-frontend:k8s
