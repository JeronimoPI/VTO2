#!/usr/bin/env bash
# Fetch the RIFE ncnn-Vulkan executable + one model (rife-v4.6) into vto-desktop/rife/ for packaging.
# Used by the build workflows; vto.spec bundles rife/ when it exists. Size is printed for the report.
set -euo pipefail
case "${RUNNER_OS:-$(uname)}" in macOS|Darwin) Z=macos;; Windows|MINGW*|MSYS*) Z=windows;; *) Z=ubuntu;; esac
curl -sfL -o rife.zip "https://github.com/nihui/rife-ncnn-vulkan/releases/download/20221029/rife-ncnn-vulkan-20221029-$Z.zip"
rm -rf rife_tmp rife && mkdir -p rife_tmp rife
if command -v unzip >/dev/null; then unzip -q rife.zip -d rife_tmp
else "$(command -v python3 || command -v python)" -c "import zipfile;zipfile.ZipFile('rife.zip').extractall('rife_tmp')"; fi
D=$(dirname "$(find rife_tmp -name 'rife-ncnn-vulkan*' -type f | head -1)")
cp "$D"/rife-ncnn-vulkan* rife/
cp "$D"/*.dll rife/ 2>/dev/null || true
cp -r "$D"/rife-v4.6 rife/
chmod +x rife/rife-ncnn-vulkan* || true
command -v lipo >/dev/null && lipo -info rife/rife-ncnn-vulkan || true
du -sh rife
rm -rf rife.zip rife_tmp
