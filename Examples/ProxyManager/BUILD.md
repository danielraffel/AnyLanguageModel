# Building ProxyManager

There are two ways to build the ProxyManager app:

## Option 1: Using Xcode (Recommended)

### Prerequisites
- macOS 13.0 or later
- Xcode 15.0 or later
- XcodeGen (for generating Xcode project)

### Install XcodeGen

```bash
brew install xcodegen
```

### Generate and Build

```bash
cd Examples/ProxyManager

# Generate Xcode project from project.yml
xcodegen generate

# Open in Xcode
open ProxyManager.xcodeproj

# Or build from command line
xcodebuild -project ProxyManager.xcodeproj -scheme ProxyManager -configuration Release build
```

The app will be built to `build/Release/ProxyManager.app`

### Run

```bash
# After building
open build/Release/ProxyManager.app

# Or use the convenience script
./run-menu-bar-app.sh
```

## Option 2: Using Make (Simplest)

The Makefile automates everything:

```bash
cd Examples/ProxyManager

# Build (generates project + compiles)
make build

# Run
make run

# Clean
make clean

# Install to /Applications
make install
```

## Option 3: Manual Swift Build (No Xcode)

**Note:** The menu bar app requires AppKit which needs macOS. This option creates a simpler CLI version.

```bash
cd Examples/ProxyManager

# Build executable
swift build -c release

# The binary will be at:
.build/release/ProxyManager
```

## What Gets Built

### macOS Menu Bar App

A complete GUI application with:
- Menu bar icon with status indicator
- Start/Stop proxy server controls
- Copy proxy URL to clipboard
- View logs
- Auto-start on launch option
- Python proxy process management

### Python Proxy Server (Included)

The `proxy/` directory contains a complete Python proxy server:
- HTTP server on port 3000
- Multi-provider support (Anthropic, OpenAI, Gemini)
- Token routing and authentication
- Session persistence with SQLite
- OAuth bridge for mobile clients

## Dependencies

### Swift (macOS App)
- macOS 13.0+
- Swift 5.9+
- AppKit
- SwiftUI

### Python (Proxy Server)
- Python 3.10+
- uv package manager
- See `proxy/pyproject.toml` for Python dependencies

## Installing uv (Required for Proxy)

The proxy uses `uv` to manage Python dependencies:

```bash
# Install uv
curl -LsSf https://astral.sh/uv/install.sh | sh

# Or via Homebrew
brew install uv

# Verify installation
uv --version
```

## First-Time Setup

After building:

1. **Install Python dependencies:**
   ```bash
   cd proxy
   uv sync
   cd ..
   ```

2. **Configure authentication** (choose one):

   **Option A: API Keys**
   ```bash
   cd proxy
   cp .env.example .env
   nano .env  # Add your API keys
   ```

   **Option B: CLI Tokens**
   ```bash
   # Authenticate with Anthropic CLI
   anthropic auth login

   # The proxy will auto-detect these tokens
   ```

3. **Run the app:**
   ```bash
   ./run-menu-bar-app.sh
   ```

4. **Start the proxy:**
   - Click the menu bar icon
   - Click "Start Proxy"
   - Status turns green when running

## Troubleshooting

### "xcodegen: command not found"

```bash
brew install xcodegen
```

### "uv: command not found"

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
# Then restart terminal or run:
source ~/.zshrc
```

### "Python module not found"

```bash
cd proxy
uv sync
```

### Build fails with signing errors

Edit `project.yml` and set:
```yaml
CODE_SIGN_STYLE: Automatic
CODE_SIGN_IDENTITY: "-"
```

Then regenerate:
```bash
xcodegen generate
```

### Port 3000 already in use

Edit `proxy/.env`:
```
PORT=3001  # Use different port
```

## Build Output

### Debug Build
- Location: `build/Debug/ProxyManager.app`
- Includes debug symbols
- Not optimized

### Release Build
- Location: `build/Release/ProxyManager.app`
- Optimized for performance
- Smaller binary size

## Clean Build

```bash
# Remove all build artifacts
make clean

# Or manually
rm -rf build/
rm -rf .build/
rm -rf ProxyManager.xcodeproj
```

## Installing System-Wide

```bash
# Build release version
make build

# Install to Applications
make install

# The app is now at:
/Applications/ProxyManager.app
```

## Development Workflow

### Edit and Test

1. Make changes to Swift files in `Sources/`
2. Rebuild: `make build`
3. Run: `make run`
4. Check logs in Console.app for debugging

### Modify Proxy

1. Edit Python files in `proxy/src/`
2. Restart proxy via menu bar app
3. Changes take effect immediately (no rebuild needed)

## CI/CD

For automated builds:

```bash
#!/bin/bash
set -e

# Install dependencies
brew install xcodegen uv

# Generate project
cd Examples/ProxyManager
xcodegen generate

# Build
xcodebuild -project ProxyManager.xcodeproj \
  -scheme ProxyManager \
  -configuration Release \
  clean build

# Install Python dependencies
cd proxy
uv sync

echo "Build complete!"
```

## Next Steps

After building successfully:

1. Read `README_ANYLANGUAGEMODEL.md` for integration guide
2. Start the proxy via menu bar app
3. Register a route (see Quick Start section)
4. Use with AnyLanguageModel!

---

**Questions?** See `README_ANYLANGUAGEMODEL.md` for usage examples and troubleshooting.
