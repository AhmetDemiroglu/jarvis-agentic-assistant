#!/bin/sh
# Jarvis.app'i derler ve ~/Applications'a kurar. Derleme ciktisi repo icinde app/build altinda kalir.
set -e
cd "$(dirname "$0")"
OUT="build/Jarvis.app"
rm -rf build && mkdir -p "$OUT/Contents/MacOS" "$OUT/Contents/Resources"
swiftc -O -o "$OUT/Contents/MacOS/Jarvis" JarvisApp.swift -framework Cocoa -framework WebKit -framework CoreLocation -framework Carbon
/usr/bin/python3 icon.py "$OUT/Contents/Resources/Jarvis.icns" || true
cat > "$OUT/Contents/Info.plist" <<P
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>Jarvis</string>
<key>CFBundleDisplayName</key><string>Jarvis</string>
<key>CFBundleIdentifier</key><string>dev.jarvis.hud</string>
<key>CFBundleExecutable</key><string>Jarvis</string>
<key>CFBundleIconFile</key><string>Jarvis</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>1.0</string>
<key>CFBundleVersion</key><string>1</string>
<key>LSMinimumSystemVersion</key><string>13.0</string>
<key>NSHighResolutionCapable</key><true/>
<key>NSLocationWhenInUseUsageDescription</key><string>Jarvis hava durumunu bulunduğun yere göre söylemek için konumunu kullanır.</string>
<key>NSLocationUsageDescription</key><string>Jarvis hava durumunu bulunduğun yere göre söylemek için konumunu kullanır.</string>
<key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
</dict></plist>
P
codesign --force --sign - "$OUT" >/dev/null 2>&1
mkdir -p "$HOME/Applications"
rm -rf "$HOME/Applications/Jarvis.app"
cp -R "$OUT" "$HOME/Applications/Jarvis.app"
echo "Kuruldu: $HOME/Applications/Jarvis.app"
