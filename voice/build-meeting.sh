#!/bin/zsh
# Toplanti kaydi yardimcisini derler. Derleme onbellegi JARVIS_CACHE_DIR altinda kalir (varsayilan ~/.jarvis/cache).
set -e
cd "$(dirname "$0")"
CACHE="${JARVIS_CACHE_DIR:-$HOME/.jarvis/cache}/jarvis-swift"
mkdir -p bin "$CACHE"
swiftc -O -swift-version 5 -module-cache-path "$CACHE" -o bin/meeting meeting.swift
echo "derlendi: $(pwd)/bin/meeting"
