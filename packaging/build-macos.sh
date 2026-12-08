#!/usr/bin/env bash
# Build dist/Jargon.dmg: drag Jargon to Applications and open it. Model included, unsigned.
set -euo pipefail
cd "$(dirname "$0")/.."

engine="${JARGON_ENGINE:-parakeet}"  # the model bundled in the app
build=build/macos
rm -rf "$build" dist/jargon dist/Jargon.app dist/Jargon.dmg
mkdir -p "$build" dist

echo "==> Fetching the model"
JARGON_MODELS_DIR="$build/models" uv run --frozen jargon download --engine "$engine"
model_dir="$(find "$build/models" -mindepth 1 -maxdepth 1 -type d | head -1)"
rm -rf "$model_dir/.cache"  # download bookkeeping, not needed in the app

echo "==> Building Jargon.app"
JARGON_MODEL_DIR="$model_dir" \
    uv run --frozen --group build pyinstaller --noconfirm \
        --workpath "$build/work" --distpath dist packaging/app/jargon.spec

echo "==> Making the disk image"
stage="$build/dmg"
mkdir -p "$stage"
cp -R dist/Jargon.app "$stage/"
ln -s /Applications "$stage/Applications"
hdiutil create -volname Jargon -srcfolder "$stage" -ov -format UDZO dist/Jargon.dmg >/dev/null

echo "Built dist/Jargon.dmg"
