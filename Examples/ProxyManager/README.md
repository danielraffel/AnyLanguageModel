# Proxy Manager - macOS Menu Bar App

A native macOS menu bar application for managing the AI Gateway Proxy server.

## Features

- **Menu Bar Integration**: Clean menu bar interface with status icons
- **Proxy Management**: Start, stop, and restart the Python proxy server
- **Connection Monitoring**: View connected apps and their details
- **URL Display**: Shows local and Tailscale URLs (click to copy)
- **Real-time Status**: Visual indicators for running/stopped/error states
- **Log Viewing**: Quick access to proxy logs

## Requirements

- macOS 13.0+
- Xcode 15.0+
- [uv](https://github.com/astral-sh/uv) (Python package manager)
- Python proxy server at `~/ai-gateway/proxy`

## Installation

### 1. Install uv (if not already installed)

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### 2. Generate Xcode Project

Install XcodeGen:

```bash
brew install xcodegen
```

Generate the project:

```bash
cd swift/examples/ProxyManager
xcodegen
```

### 3. Open and Build

```bash
open ProxyManager.xcodeproj
```

Build and run in Xcode (⌘R)

## Project Structure

```
swift/examples/ProxyManager/
├── project.yml                          # XcodeGen configuration
├── Sources/
│   ├── ProxyManagerApp.swift           # Main app entry point
│   ├── MenuBarController.swift         # Menu bar UI and logic
│   ├── ProxyProcess.swift              # Proxy process management
│   ├── ConnectionMonitor.swift         # Connection tracking
│   └── Models/
│       └── ConnectedApp.swift          # Data models
└── Resources/
    └── Assets.xcassets/                # App assets
```

## How It Works

### Proxy Process Management

The app launches the Python proxy using `uv run python -m src.proxy_server` and monitors its output to:

1. Detect when URLs are ready
2. Parse local and Tailscale URLs
3. Monitor for errors
4. Log all output to `~/.proxy-manager/logs/proxy.log`

### Connection Monitoring

The app polls the `/connections/list` endpoint every 5 seconds to display:

- Connected app names
- Device names
- Provider being used
- Model being used
- Number of sessions

### Menu Bar Interface

- **Status Icon**:
  - Green circle = Running
  - Empty circle = Stopped
  - Red exclamation = Error
- **URL Items**: Click to copy to clipboard
- **Connected Apps**: Shows active connections with details
- **Actions**: Start/Stop/Restart proxy
- **Utilities**: View logs, settings

## Development

### Building from Command Line

```bash
cd swift/examples/ProxyManager
xcodegen
xcodebuild -project ProxyManager.xcodeproj -scheme ProxyManager
```

### Debugging

Logs are written to:
- App logs: Check Xcode console
- Proxy logs: `~/.proxy-manager/logs/proxy.log`

### Key Components

1. **ProxyProcess**: Manages the Python subprocess
   - Finds `uv` executable
   - Launches proxy with correct working directory
   - Monitors stdout/stderr
   - Parses output for URLs

2. **MenuBarController**: Coordinates UI
   - Creates menu bar item
   - Updates status icons
   - Handles user actions
   - Displays connection info

3. **ConnectionMonitor**: Tracks connections
   - Polls `/connections/list` endpoint
   - Converts JSON to Swift models
   - Updates menu bar display

## Troubleshooting

### Proxy Won't Start

1. Check if `uv` is installed: `which uv`
2. Check if proxy exists: `ls ~/ai-gateway/proxy`
3. View logs: Click "View Logs..." in menu

### URLs Not Showing

- Wait a few seconds after starting
- Check proxy output in logs
- Ensure proxy is running on port 3000

### No Connected Apps

- Apps must register routes with metadata
- Check `/connections/list` endpoint directly
- Ensure proxy is running

## Future Enhancements

- [ ] Settings window for configuration
- [ ] Custom proxy path
- [ ] Port selection
- [ ] Auto-start on login
- [ ] Notification center integration
- [ ] Performance metrics
- [ ] Dark mode icon support
