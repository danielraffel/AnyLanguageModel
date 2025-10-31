# Installation & Usage Guide

Complete guide to installing, building, and using the Proxy Manager menu bar app.

## Table of Contents

1. [Prerequisites](#prerequisites)
2. [Installation](#installation)
3. [Building the App](#building-the-app)
4. [Using the App](#using-the-app)
5. [Troubleshooting](#troubleshooting)
6. [Uninstallation](#uninstallation)

## Prerequisites

Before you begin, ensure you have:

### Required

1. **macOS 13.0 or later**
   ```bash
   sw_vers
   ```

2. **Xcode 15.0 or later**
   - Install from Mac App Store
   - Or download from [developer.apple.com](https://developer.apple.com/xcode/)

3. **Python Proxy Server**
   - Must be located at `~/ai-gateway/proxy`
   - Verify with: `ls ~/ai-gateway/proxy`

### Optional but Recommended

4. **Homebrew** (for easy dependency installation)
   ```bash
   /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
   ```

## Installation

### Method 1: Automated (Recommended)

Use the Makefile to install all dependencies:

```bash
cd ~/ai-gateway/swift/examples/ProxyManager
make install
```

This will install:
- XcodeGen (via Homebrew)
- uv (Python package manager)

### Method 2: Manual Installation

#### Step 1: Install XcodeGen

```bash
brew install xcodegen
```

Or download from [GitHub](https://github.com/yonaskolb/XcodeGen).

#### Step 2: Install uv

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Then restart your terminal or source your profile:
```bash
source ~/.zshrc  # or ~/.bashrc
```

#### Step 3: Verify Installation

```bash
xcodegen --version
uv --version
```

## Building the App

### Method 1: Using Make (Easiest)

```bash
cd ~/ai-gateway/swift/examples/ProxyManager

# Show available commands
make help

# Generate project and build
make build

# Build and run immediately
make run
```

### Method 2: Using Build Script

```bash
cd ~/ai-gateway/swift/examples/ProxyManager
./build.sh
open build/Release/ProxyManager.app
```

### Method 3: Using Xcode

```bash
cd ~/ai-gateway/swift/examples/ProxyManager

# Generate project
make generate
# or: xcodegen

# Open in Xcode
make open
# or: open ProxyManager.xcodeproj
```

Then in Xcode:
1. Select "ProxyManager" scheme
2. Press ⌘R to build and run
3. Or Product → Run

### Method 4: Command Line Only

```bash
cd ~/ai-gateway/swift/examples/ProxyManager

# Generate project
xcodegen

# Build
xcodebuild -project ProxyManager.xcodeproj \
           -scheme ProxyManager \
           -configuration Release

# Run
open build/Release/ProxyManager.app
```

## Using the App

### First Launch

1. **Start the app** using any method above
2. **Look for the icon** in your menu bar (top right)
3. **Wait a moment** for the proxy to start
4. **Icon will turn green** when proxy is running

### Menu Bar Icon States

- 🟢 **Green circle**: Proxy is running
- ⚪ **Empty circle**: Proxy is stopped
- 🔴 **Red exclamation**: Error occurred

### Menu Features

#### 1. Connection URLs

```
Local: http://192.168.1.100:3000
Tailscale: http://100.64.1.2:3000 ✓
```

- **Click any URL** to copy to clipboard
- **Local URL**: Use on the same machine
- **Tailscale URL**: Use from any device on your Tailscale network

#### 2. Connected Apps

Shows apps currently using the proxy:

```
Connected Apps
  └─ Terminal App (iPhone 15 Pro)
       Provider: anthropic
       Model: sonnet
```

- Updates every 5 seconds
- Shows app name and device
- Displays provider and model in use

#### 3. Control Actions

- **Stop Proxy** (⌘S): Stop the Python proxy server
- **Start Proxy** (⌘S): Start the Python proxy server
- **Restart Proxy** (⌘R): Restart the proxy (stop + start)

#### 4. Utilities

- **View Logs...** (⌘L): Opens proxy logs in default text editor
- **Settings...** (⌘,): Opens proxy directory in Finder
- **Quit** (⌘Q): Stop proxy and exit app

### Keyboard Shortcuts

| Action | Shortcut |
|--------|----------|
| Start/Stop Proxy | ⌘S |
| Restart Proxy | ⌘R |
| View Logs | ⌘L |
| Settings | ⌘, |
| Quit | ⌘Q |

### Log Files

Logs are saved to: `~/.proxy-manager/logs/proxy.log`

View in terminal:
```bash
# View logs
cat ~/.proxy-manager/logs/proxy.log

# Follow logs in real-time
tail -f ~/.proxy-manager/logs/proxy.log

# Or use Make
make logs
```

## Advanced Usage

### Auto-Start on Login

1. Open **System Settings**
2. Go to **General** → **Login Items**
3. Click the **+** button
4. Navigate to `build/Release/ProxyManager.app`
5. Add the app

Alternatively, move the app to `/Applications` and add it:
```bash
cp -r build/Release/ProxyManager.app /Applications/
```

Then add from `/Applications/ProxyManager.app`.

### Custom Proxy Path

Currently hardcoded to `~/ai-gateway/proxy`. To change:

1. Edit `Sources/ProxyProcess.swift`
2. Find: `proxyPath = "\(homeDir)/ai-gateway/proxy"`
3. Change to your path
4. Rebuild: `make build`

### Custom Port

The app expects proxy on port 3000. To change:

1. Edit `Sources/ConnectionMonitor.swift`
2. Find: `proxyBaseURL: String = "http://localhost:3000"`
3. Change port
4. Rebuild: `make build`

## Troubleshooting

### Problem: "uv not found" error

**Solution**:
```bash
# Install uv
curl -LsSf https://astral.sh/uv/install.sh | sh

# Add to PATH (if not automatic)
export PATH="$HOME/.local/bin:$PATH"

# Restart terminal
exec $SHELL
```

### Problem: Proxy won't start

**Diagnostics**:
```bash
# Check if proxy directory exists
ls ~/ai-gateway/proxy

# Check if uv can run proxy
cd ~/ai-gateway/proxy
uv run python -m src.proxy_server

# Check logs
cat ~/.proxy-manager/logs/proxy.log
```

**Solutions**:
1. Ensure proxy is at correct path
2. Verify uv is installed and in PATH
3. Check Python dependencies are installed
4. Review error in logs

### Problem: No URLs showing in menu

**Diagnostics**:
- Wait 5-10 seconds after starting
- Check proxy is actually running
- View logs to see startup output

**Solution**:
```bash
# Check if proxy started
lsof -i :3000

# View logs
tail -20 ~/.proxy-manager/logs/proxy.log
```

### Problem: No connected apps showing

**Diagnostics**:
- Ensure proxy is running
- Check if apps are actually connected
- Test endpoint manually:
  ```bash
  curl http://localhost:3000/connections/list
  ```

**Solution**:
- Apps must register with metadata (app_name, bundle_id)
- Endpoint must return valid JSON
- Check proxy logs for errors

### Problem: Build fails in Xcode

**Diagnostics**:
```bash
# Clean and rebuild
make clean
make generate
make build
```

**Solution**:
- Ensure XcodeGen is installed
- Check project.yml syntax
- Clean derived data: ⌘⇧K in Xcode
- Restart Xcode

### Problem: App crashes on launch

**Diagnostics**:
- Check Console.app for crash logs
- Look for "ProxyManager" in logs
- Check app logs

**Solution**:
- Ensure proxy directory exists
- Verify permissions on directories
- Check uv is executable
- Review stack trace in Console

### Getting Help

1. **Check logs**: `~/.proxy-manager/logs/proxy.log`
2. **Test proxy manually**: `make test-proxy`
3. **Verify installation**: `make install`
4. **View architecture**: See [ARCHITECTURE.md](ARCHITECTURE.md)
5. **Read docs**: See [README.md](README.md)

## Uninstallation

### Remove the App

```bash
# If in /Applications
rm -rf /Applications/ProxyManager.app

# If in build directory
rm -rf ~/ai-gateway/swift/examples/ProxyManager/build

# Remove Xcode project (will be regenerated)
rm -rf ~/ai-gateway/swift/examples/ProxyManager/ProxyManager.xcodeproj
```

### Remove Logs

```bash
rm -rf ~/.proxy-manager
```

### Remove Dependencies (Optional)

```bash
# Uninstall XcodeGen
brew uninstall xcodegen

# Uninstall uv
rm -rf ~/.local/bin/uv
rm -rf ~/.local/share/uv
```

### Remove from Login Items

1. Open **System Settings**
2. Go to **General** → **Login Items**
3. Select **ProxyManager**
4. Click the **-** button

## Next Steps

- Configure providers in the proxy
- Connect apps using the displayed URLs
- Monitor connections in the menu
- View logs for debugging

## Additional Resources

- [QUICKSTART.md](QUICKSTART.md) - Quick start guide
- [README.md](README.md) - Detailed documentation
- [ARCHITECTURE.md](ARCHITECTURE.md) - Technical architecture
- [Makefile](Makefile) - Available make commands

## Support

For issues or questions:
1. Check the [Troubleshooting](#troubleshooting) section
2. Review logs at `~/.proxy-manager/logs/proxy.log`
3. Test proxy manually: `make test-proxy`
4. Check the Python proxy documentation
