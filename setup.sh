#!/usr/bin/env bash
# Installs dependencies and downloads the free voice model (about 350 MB).
set -euo pipefail
cd "$(dirname "$0")"
python3 -m pip install -r requirements.txt
python3 -m playwright install chromium
mkdir -p models
base=https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0
for f in kokoro-v1.0.onnx voices-v1.0.bin; do
  [ -f "models/$f" ] || { curl -fL -o "models/$f.part" "$base/$f" && mv "models/$f.part" "models/$f"; }
done
