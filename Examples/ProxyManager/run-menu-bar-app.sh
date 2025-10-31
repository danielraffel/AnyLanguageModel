#!/bin/bash
# Convenience script to launch the ProxyManager menu bar app
# Finds the most recent build and opens it

APP=$(find ~/Library/Developer/Xcode/DerivedData -name "ProxyManager.app" -type d 2>/dev/null | head -n 1)

if [ -z "$APP" ]; then
    echo "❌ ProxyManager.app not found"
    echo ""
    echo "Build it first:"
    echo "  cd macos/ProxyManager"
    echo "  open ProxyManager.xcodeproj"
    echo "  Press ⌘R in Xcode"
    echo ""
    echo "Or see: macos/ProxyManager/QUICKSTART.md"
    exit 1
fi

echo "✅ Found ProxyManager.app"
echo "📂 $APP"
echo ""
echo "🚀 Launching..."

open "$APP"
