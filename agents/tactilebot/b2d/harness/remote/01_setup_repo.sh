#!/usr/bin/env bash
# Pegasus: clone the official Bench2Dex at the pinned commit (idempotent; stops on any error).
set -euo pipefail
B=/data/VLA/tingying/b2d
mkdir -p $B/.cache
cd $B
[ -d Bench2Dex/.git ] || git clone https://github.com/Bench2Dex/Bench2Dex.git Bench2Dex
git -C Bench2Dex fetch --quiet origin
git -C Bench2Dex checkout --quiet fd90dcc625b66c2e535a8b25bcf75bc81c7b080d
printf '%s\n' '.env' '*.egg-info/' '.cache/' '__pycache__/' >> Bench2Dex/.git/info/exclude
sort -u Bench2Dex/.git/info/exclude -o Bench2Dex/.git/info/exclude
echo "HEAD: $(git -C Bench2Dex rev-parse HEAD)"
echo "dirty files: $(git -C Bench2Dex status --short | wc -l)"
