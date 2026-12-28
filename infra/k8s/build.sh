#!/bin/sh
set -eu
release=${DEID_RELEASE:-h1-20261206}
tag=${IMAGE_TAG:-k8s}
python=${PYTHON:-.venv/bin/python}
"$python" -c 'from pathlib import Path; import sys; from modeling.release import verify; p = Path(sys.argv[1]); verify(p)["version"] == p.name or sys.exit("Unexpected release version")' "artifacts/releases/$release"
docker build --build-arg DEID_WITH_NER=1 -f backend/Dockerfile -t medical-deid-api:base .
bundle=$(mktemp -d)
trap 'rm -rf "$bundle"' EXIT
cp -R "artifacts/releases/$release" "$bundle/release"
cp artifacts/ocr/ppocrv6-tiny-cyrillic.onnx "$bundle/ppocr.onnx"
cat > "$bundle/Dockerfile" <<'DOCKER'
FROM medical-deid-api:base
ARG DEID_RELEASE
ENV DEID_RELEASE=$DEID_RELEASE
COPY release /models/release
COPY ppocr.onnx /models/ppocr.onnx
DOCKER
docker build --build-arg DEID_RELEASE="$release" -t medical-deid-api:"$tag" "$bundle"
docker build -f frontend/Dockerfile -t medical-deid-frontend:"$tag" .
"${KIND:-./artifacts/tooling/kind}" load docker-image --name "${KIND_CLUSTER:-medical-deid}" medical-deid-api:"$tag" medical-deid-frontend:"$tag"
