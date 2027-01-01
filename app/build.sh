#!/bin/bash
# Build Agent Hub from the Swift files here. Needs only Apple's Command Line Tools.
#   ./build.sh            build into ./build
#   APP_DIR=... ./build.sh install    also copy it there (default: ~/Applications). manage.py does this for you.
set -euo pipefail
cd "$(dirname "$0")"; APP="build/Agent Hub.app"; C="$APP/Contents"
rm -rf "$APP"; mkdir -p "$C/MacOS" "$C/Resources"
if [ ! -f build/icon.icns ] || [ icon.swift -nt build/icon.icns ]; then
  mkdir -p build/i.iconset; swiftc icon.swift -o build/mkicon; build/mkicon build/i.iconset
  iconutil -c icns build/i.iconset -o build/icon.icns; rm -r build/i.iconset build/mkicon
fi
cp build/icon.icns "$C/Resources/icon.icns"
cat > "$C/Info.plist" <<P
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>Agent Hub</string>
<key>CFBundleIdentifier</key><string>${BUNDLE_ID:-io.github.agent-hub.menu}</string>
<key>CFBundleExecutable</key><string>AIHub</string>
<key>CFBundleIconFile</key><string>icon</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>$(cat ../VERSION)</string>
<key>CFBundleVersion</key><string>1</string>
<key>LSMinimumSystemVersion</key><string>14.0</string>
<key>LSApplicationCategoryType</key><string>public.app-category.developer-tools</string>
<key>NSHighResolutionCapable</key><true/>
<key>LSUIElement</key><true/>
</dict></plist>
P
nice swiftc -O -parse-as-library -target "$(uname -m)-apple-macosx14.0" Model.swift Views.swift Pages.swift -o "$C/MacOS/AIHub"
codesign --force --sign - "$APP" 2>/dev/null; codesign --verify "$APP"
echo "built $APP"
if [ "${1:-}" = install ]; then d="${APP_DIR:-$HOME/Applications}"; mkdir -p "$d"; rm -rf "$d/Agent Hub.app"; cp -R "$APP" "$d/"; echo "installed in $d"; fi
