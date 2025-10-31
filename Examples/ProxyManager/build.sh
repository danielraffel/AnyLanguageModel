#!/bin/bash

# Build script for Proxy Manager

set -e

echo "🔧 Generating Xcode project..."
xcodegen

echo "🔨 Building Proxy Manager..."
xcodebuild -project ProxyManager.xcodeproj -scheme ProxyManager -configuration Release

echo "✅ Build complete!"
echo ""
echo "📦 App location: build/Release/ProxyManager.app"
echo ""
echo "To run:"
echo "  open build/Release/ProxyManager.app"
