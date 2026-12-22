#!/usr/bin/env bash
# Install dependencies and copy browser libraries into web/vendor.
set -euo pipefail
cd "$(dirname "$0")/.."
TH_COMMIT=7dfb8c08d76ade04d399c9f93347d606cfa426f1
[ -f config.yaml ] || cp config.example.yaml config.yaml
uv sync --python 3.12
npm ci --silent
V=web/vendor; mkdir -p $V/three/build $V/three/examples $V/vad $V/talkinghead $V/avatars $V/lam $V/anime
cp node_modules/three/build/three.{module,core}.js $V/three/build/
cp -r node_modules/three/examples/jsm $V/three/examples/
cp node_modules/@ricky0123/vad-web/dist/{bundle.min.js,silero_vad_v5.onnx,vad.worklet.bundle.min.js} $V/vad/
cp node_modules/onnxruntime-web/dist/ort.wasm.min.js node_modules/onnxruntime-web/dist/ort-wasm-simd-threaded.{mjs,wasm} $V/vad/
cp node_modules/gaussian-splat-renderer-for-lam/{build/gaussian-splat-renderer-for-lam.module.js,LICENSE} $V/lam/
cp node_modules/animejs/dist/bundles/anime.esm.min.js $V/anime/anime.js
cp node_modules/animejs/LICENSE.md $V/anime/LICENSE
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
git -C "$T" init -q
git -C "$T" fetch -q --depth 1 https://github.com/met4citizen/TalkingHead "$TH_COMMIT"
git -C "$T" checkout -q FETCH_HEAD
cp "$T"/modules/*.{mjs,js} "$T"/LICENSE $V/talkinghead/
cp "$T"/avatars/{brunette,avaturn,avatarsdk}.glb $V/avatars/
echo "Done"
