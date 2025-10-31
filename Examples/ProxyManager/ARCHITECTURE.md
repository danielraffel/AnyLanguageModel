# Proxy Manager Architecture

## Overview

Proxy Manager is a native macOS menu bar application that manages the AI Gateway Python proxy server. It provides a simple interface for starting/stopping the proxy, viewing connection URLs, and monitoring connected applications.

## Architecture Diagram

```
┌─────────────────────────────────────────────────────────┐
│                    Menu Bar Icon                         │
│                  (Status Indicator)                      │
└────────────────────┬────────────────────────────────────┘
                     │
                     ▼
┌─────────────────────────────────────────────────────────┐
│              MenuBarController                           │
│  - Manages menu UI and user interactions                │
│  - Updates status icons                                 │
│  - Handles URL copying                                  │
│  - Displays connected apps                              │
└──────────┬──────────────────────┬───────────────────────┘
           │                      │
           ▼                      ▼
┌──────────────────────┐  ┌──────────────────────────────┐
│   ProxyProcess       │  │   ConnectionMonitor          │
│                      │  │                              │
│ - Starts Python      │  │ - Polls /connections/list   │
│   proxy via uv       │  │ - Updates every 5 seconds   │
│ - Monitors output    │  │ - Converts to ConnectedApp  │
│ - Parses URLs        │  │   models                    │
│ - Logs to file       │  │                              │
└──────────┬───────────┘  └──────────┬───────────────────┘
           │                         │
           ▼                         ▼
┌─────────────────────────────────────────────────────────┐
│              Python Proxy Server                         │
│         (~/ai-gateway/proxy)                            │
│                                                          │
│  - Runs via: uv run python -m src.proxy_server         │
│  - Listens on port 3000                                │
│  - Provides /connections/list endpoint                 │
│  - Outputs URLs on startup                             │
└─────────────────────────────────────────────────────────┘
```

## Component Details

### 1. ProxyManagerApp.swift

**Purpose**: Main application entry point

**Key Responsibilities**:
- Sets up the app delegate
- Hides dock icon (menu bar only mode)
- Handles app termination

**Code Structure**:
```swift
@main
struct ProxyManagerApp: App
class AppDelegate: NSApplicationDelegate
```

### 2. MenuBarController.swift

**Purpose**: Menu bar UI and interaction logic

**Key Features**:
- Status bar icon with color-coded states
- URL display with copy functionality
- Connected apps submenu
- Start/Stop/Restart actions
- Logs and settings access

**State Management**:
- Observes ProxyProcess status changes
- Observes URL discovery events
- Observes connection updates
- Updates UI on main thread

**Menu Structure**:
```
AI Gateway Proxy
────────────────
Local: http://192.168.1.100:3000     (click to copy)
Tailscale: http://100.64.1.2:3000    (click to copy)
────────────────
Connected Apps
  └─ App Name (Device)
       Provider: anthropic
       Model: sonnet
────────────────
Stop Proxy      (⌘S)
Restart Proxy   (⌘R)
────────────────
View Logs...    (⌘L)
Settings...     (⌘,)
────────────────
Quit            (⌘Q)
```

### 3. ProxyProcess.swift

**Purpose**: Manage Python proxy subprocess

**Key Features**:
- Finds `uv` executable in common paths
- Launches proxy with correct working directory
- Captures stdout/stderr
- Parses output for URLs
- Writes logs to `~/.proxy-manager/logs/proxy.log`

**Process Lifecycle**:
```
start() → Process.run() → Monitor output → Parse URLs
                      ↓
                   Running
                      ↓
stop() → Process.terminate() → Stopped
                      ↓
restart() → stop() + delay + start()
```

**URL Parsing**:
- Regex pattern: `http[s]?://[^\s]+`
- Looks for "Local:" and "Tailscale:" markers
- Extracts and cleans URLs
- Notifies MenuBarController via callback

### 4. ConnectionMonitor.swift

**Purpose**: Track connected applications

**Key Features**:
- Polls `/connections/list` every 5 seconds
- Converts JSON responses to Swift models
- Updates menu bar display

**API Integration**:
```swift
GET http://localhost:3000/connections/list

Response:
{
  "connections": [
    {
      "app_name": "Terminal App",
      "bundle_id": "com.aigateway.terminal",
      "device_name": "iPhone 15 Pro",
      "provider": "anthropic",
      "model": "sonnet",
      "connected_at": "2025-10-04T10:30:00Z",
      "session_count": 3,
      "last_activity": "2025-10-04T10:35:22Z"
    }
  ],
  "total_connections": 1
}
```

### 5. Models/ConnectedApp.swift

**Purpose**: Data model for connected applications

**Properties**:
- `id`: Unique identifier (bundle_id)
- `appName`: Display name
- `bundleId`: App bundle identifier
- `deviceName`: Device name
- `provider`: AI provider (anthropic, openai, etc.)
- `model`: Model being used
- `connectedAt`: ISO 8601 timestamp
- `sessionCount`: Number of sessions
- `lastActivity`: Last activity timestamp

**Computed Properties**:
- `displayName`: "App Name (Device)"
- `formattedConnectionTime`: Relative time (e.g., "5 min ago")

## Data Flow

### Startup Sequence

1. **App Launch**
   ```
   ProxyManagerApp → AppDelegate.didFinishLaunching
   → MenuBarController.init()
   → ProxyProcess.start()
   ```

2. **Proxy Startup**
   ```
   ProxyProcess.start() → Find uv → Launch process
   → Monitor output → Parse URLs → Notify MenuBarController
   ```

3. **Menu Update**
   ```
   MenuBarController receives URLs → Update menu items
   → Start ConnectionMonitor → Begin polling
   ```

### Runtime Updates

1. **Status Changes**
   ```
   ProxyProcess detects termination
   → Update status enum
   → Call onStatusChange callback
   → MenuBarController updates icon
   ```

2. **Connection Monitoring**
   ```
   Timer fires every 5s
   → Fetch /connections/list
   → Parse JSON
   → Convert to [ConnectedApp]
   → Call onConnectionsUpdate callback
   → MenuBarController updates menu
   ```

3. **User Actions**
   ```
   User clicks Start/Stop
   → MenuBarController.toggleProxy()
   → ProxyProcess.start() or .stop()
   → Status change propagates back
   ```

## Error Handling

### ProxyProcess Errors

- **uv not found**: Sets status to `.error`, shows in logs
- **Process fails to start**: Catches exception, sets `.error`
- **Process crashes**: Termination handler checks exit code
- **Abnormal termination**: Interrupt signal sent after 1s delay

### ConnectionMonitor Errors

- **Network errors**: Logged to console, menu shows "None"
- **JSON decode errors**: Logged, previous state retained
- **Timeout**: URLSession default timeout, retries on next poll

### Menu Updates

- All UI updates dispatched to main thread
- Status changes are immediate
- Connection updates batched every 5s

## File Locations

### App Files
- **Source**: `~/ai-gateway/swift/examples/ProxyManager/Sources/`
- **Resources**: `~/ai-gateway/swift/examples/ProxyManager/Resources/`
- **Project**: `~/ai-gateway/swift/examples/ProxyManager/project.yml`

### Runtime Files
- **Logs**: `~/.proxy-manager/logs/proxy.log`
- **Proxy**: `~/ai-gateway/proxy/`
- **uv**: `~/.local/bin/uv` or `/usr/local/bin/uv`

## Build System

### XcodeGen Configuration

The `project.yml` file defines:
- Deployment target: macOS 13.0
- Bundle ID: com.aigateway.proxymanager
- LSUIElement: true (menu bar app, no dock icon)
- Pre-build script to check uv installation

### Build Process

1. `xcodegen` → Generates `.xcodeproj` from `project.yml`
2. Xcode builds Swift sources
3. Links frameworks: AppKit, SwiftUI
4. Bundles resources and assets
5. Creates `.app` bundle

## Dependencies

### External Tools
- **uv**: Python package manager (required at runtime)
- **XcodeGen**: Project generator (required at build time)

### System Frameworks
- **AppKit**: Menu bar and native UI
- **SwiftUI**: App structure
- **Foundation**: Core utilities, networking

### Python Dependencies
- Python proxy at `~/ai-gateway/proxy`
- Must support `uv run python -m src.proxy_server`
- Must provide `/connections/list` endpoint

## Extension Points

### Adding New Features

1. **New Menu Items**: Add to `MenuBarController.setupMenu()`
2. **New Status States**: Extend `ProxyStatus` enum
3. **New Connection Data**: Extend `ConnectedApp` model
4. **New Proxy Endpoints**: Add to `ConnectionMonitor`

### Configuration Options

Currently hardcoded, but can be extended:
- Proxy path: `~/ai-gateway/proxy`
- Proxy URL: `http://localhost:3000`
- Poll interval: 5 seconds
- Log path: `~/.proxy-manager/logs/`

## Testing Strategy

### Manual Testing
1. Build and run in Xcode
2. Verify menu bar icon appears
3. Check proxy starts automatically
4. Verify URLs display correctly
5. Test Start/Stop/Restart
6. Verify connection monitoring
7. Check log file creation

### Integration Points
1. Proxy must respond to `/connections/list`
2. Proxy must output URLs in expected format
3. `uv` must be in PATH or standard locations

## Performance Considerations

- **Polling interval**: 5s balances responsiveness and efficiency
- **Main thread updates**: UI updates dispatched asynchronously
- **Log rotation**: Not implemented (logs grow unbounded)
- **Memory**: Minimal, only stores current menu state

## Security

- No credentials stored in app
- Proxy credentials managed by Python server
- Logs may contain URLs (localhost only)
- No network exposure (localhost polling only)

## Future Improvements

1. **Settings Window**
   - Custom proxy path
   - Port configuration
   - Auto-start on login
   - Poll interval adjustment

2. **Enhanced Monitoring**
   - Request/response metrics
   - Error rate tracking
   - Provider usage stats

3. **Notifications**
   - Connection/disconnection alerts
   - Error notifications
   - Update available

4. **Log Management**
   - Log rotation
   - Log level filtering
   - In-app log viewer
