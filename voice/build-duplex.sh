#!/bin/zsh
# Cift yonlu ses yardimcisini derler. Derleme onbellegi JARVIS_CACHE_DIR altinda kalir (varsayilan ~/.jarvis/cache).
set -e
cd "$(dirname "$0")"
CACHE="${JARVIS_CACHE_DIR:-$HOME/.jarvis/cache}/jarvis-swift"
mkdir -p bin "$CACHE"
swiftc -O -module-cache-path "$CACHE" -o bin/duplex duplex.swift
echo "derlendi: $(pwd)/bin/duplex"
