# Quick Start Guide

Get the Proxy Manager menu bar app up and running in 3 steps.

## Prerequisites

Make sure you have:

1. **uv installed** - Python package manager
   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

2. **XcodeGen installed** - Project generator
   ```bash
   brew install xcodegen
   ```

3. **Proxy server** - Must be at `~/ai-gateway/proxy`

## Step 1: Generate Xcode Project

```bash
cd swift/examples/ProxyManager
xcodegen
```

This creates `ProxyManager.xcodeproj` from `project.yml`

## Step 2: Open in Xcode

```bash
open ProxyManager.xcodeproj
```

## Step 3: Build and Run

Press `⌘R` or click the Play button in Xcode

The app will:
1. Appear in your menu bar
2. Automatically start the Python proxy
3. Display connection URLs
4. Show connected apps

## Using the App

### Menu Bar Icon States

- 🟢 Green circle = Proxy running
- ⚪ Empty circle = Proxy stopped
- 🔴 Red exclamation = Error

### Menu Options

- **URLs**: Click to copy to clipboard
  - Local: For same machine
  - Tailscale: For remote access

- **Connected Apps**: Shows which apps are using the proxy
  - App name and device
  - Provider and model being used

- **Actions**:
  - Stop/Start Proxy
  - Restart Proxy
  - View Logs (opens log file)
  - Settings (opens proxy directory)

- **Quit**: Stops proxy and exits app

## Alternative: Build from Terminal

```bash
cd swift/examples/ProxyManager
./build.sh
```

Then run:
```bash
open build/Release/ProxyManager.app
```

## Troubleshooting

### "uv not found" error

Install uv:
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
source ~/.zshrc  # or ~/.bashrc
```

### Proxy won't start

1. Check proxy exists:
   ```bash
   ls ~/ai-gateway/proxy
   ```

2. Test manually:
   ```bash
   cd ~/ai-gateway/proxy
   uv run python -m src.proxy_server
   ```

3. Check logs:
   ```bash
   cat ~/.proxy-manager/logs/proxy.log
   ```

### No URLs showing

Wait 3-5 seconds after starting. The app parses URLs from proxy startup output.

## Next Steps

- Configure providers in the proxy
- Connect apps using displayed URLs
- Monitor connections in the menu
- View logs for debugging

## Development

To modify the app:

1. Edit Swift files in `Sources/`
2. Update `project.yml` for build settings
3. Run `xcodegen` to regenerate project
4. Build and test in Xcode

## File Locations

- **App**: `swift/examples/ProxyManager/`
- **Logs**: `~/.proxy-manager/logs/proxy.log`
- **Proxy**: `~/ai-gateway/proxy`

## Support

See the main [README.md](README.md) for detailed documentation.
