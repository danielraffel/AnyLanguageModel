# ProxyManager for AnyLanguageModel

A macOS menu bar app that manages a local AI gateway proxy, enabling AnyLanguageModel to bypass OAuth token restrictions and use centralized authentication.

## What This Solves

**Problem:** Anthropic's OAuth tokens obtained through Claude Code are restricted and cannot be used for general API access with AnyLanguageModel.

**Solution:** This proxy acts as a middleman between AnyLanguageModel and AI providers (Anthropic, OpenAI, Google Gemini), handling authentication server-side while your Swift code uses simple proxy tokens.

```
AnyLanguageModel → Proxy (localhost:3000) → AI Provider APIs
                   (handles auth)            (Anthropic/OpenAI/Gemini)
```

## Features

- **Menu Bar GUI**: One-click start/stop, visual status, URL copying
- **Multi-Provider**: Supports Anthropic Claude, OpenAI GPT, Google Gemini
- **Flexible Auth**: API keys, CLI tokens, or OAuth
- **Token Routing**: Each client gets a UUID proxy token
- **Session History**: SQLite-backed conversation persistence
- **No Token Restrictions**: Bypasses "Claude Code only" OAuth limitations

## Quick Start

### 1. Install Dependencies

The proxy requires Python with uv package manager:

```bash
# Install uv if not already installed
curl -LsSf https://astral.sh/uv/install.sh | sh

# Or via Homebrew
brew install uv
```

### 2. Configure Authentication

Choose your preferred auth method:

#### Option A: API Keys (Simplest)

```bash
cd Examples/ProxyManager/proxy
cp .env.example .env

# Edit .env and add your API keys
nano .env
```

Add:
```
ANTHROPIC_API_KEY=your_anthropic_key
OPENAI_API_KEY=your_openai_key
```

#### Option B: CLI Tokens (Recommended)

Authenticate with provider CLIs:

```bash
# Anthropic
anthropic auth login

# OpenAI (if you have their CLI)
openai auth login
```

The proxy will auto-detect these tokens.

### 3. Build and Run

```bash
cd Examples/ProxyManager

# Build the app (requires Xcode)
./build.sh

# Or use make
make build

# Run the menu bar app
./run-menu-bar-app.sh
```

The app appears in your menu bar with a status indicator. Click to start/stop the proxy.

### 4. Use with AnyLanguageModel

#### Step 1: Start Proxy and Register Route

With the proxy running (green status in menu bar), register a route:

```bash
# Register Anthropic route
curl -X POST http://localhost:3000/register_route \
  -H "Content-Type: application/json" \
  -d '{
    "provider": "anthropic",
    "credential_type": "cli"
  }'
```

Response:
```json
{
  "token": "abc123-def456-789xyz",
  "provider": "anthropic",
  "status": "active"
}
```

Save this token - you'll use it in your Swift code.

#### Step 2: Use Proxy Token in AnyLanguageModel

```swift
import AnyLanguageModel

// Instead of OAuth or direct API key, use proxy
let model = AnthropicLanguageModel(
    baseURL: URL(string: "http://localhost:3000/v1/messages")!,
    apiKey: "abc123-def456-789xyz", // Your proxy token from Step 1
    model: "claude-sonnet-4-5-20250929"
)

let session = LanguageModelSession(model: model)
let response = try await session.respond {
    Prompt("Hello from AnyLanguageModel via proxy!")
}

print(response.content)
```

That's it! All API calls now route through the proxy, which handles authentication.

## How It Works

### Architecture

```
┌─────────────────────────┐
│  AnyLanguageModel App   │
│  (Your Swift Code)      │
└──────────┬──────────────┘
           │ HTTP Request
           │ Header: x-api-key: abc123-def456
           ↓
┌─────────────────────────┐
│  ProxyManager           │
│  Menu Bar App           │
│  ├─ Python Proxy Server │
│  │  └─ localhost:3000   │
│  └─ SwiftUI GUI         │
└──────────┬──────────────┘
           │ Looks up route for token abc123-def456
           │ Finds: provider=anthropic, auth=CLI
           │
           ↓
┌─────────────────────────┐
│  Provider CLI Tokens    │
│  ~/.config/anthropic/   │
│  credentials.json       │
└──────────┬──────────────┘
           │ Retrieves auth token
           │
           ↓
┌─────────────────────────┐
│  Anthropic API          │
│  api.anthropic.com      │
└─────────────────────────┘
```

### Authentication Flow

1. **ProxyManager starts** → Python server listens on port 3000
2. **Register route** → Associate proxy token with provider + auth method
3. **AnyLanguageModel sends request** → Uses proxy URL + proxy token
4. **Proxy looks up token** → Finds which provider and auth to use
5. **Proxy adds real auth** → Uses CLI token or API key server-side
6. **Proxy forwards request** → To Anthropic/OpenAI/Gemini API
7. **Response streams back** → Through proxy to AnyLanguageModel

### Why This Bypasses OAuth Restrictions

**The Problem:**
- Anthropic's OAuth tokens have client ID: `9d1c250a-e61b-44d9-88ed-5944d1962f5e`
- This ID is restricted: "only authorized for use with Claude Code"
- Direct API calls from AnyLanguageModel fail

**The Solution:**
- Proxy uses **CLI tokens** instead of OAuth tokens
- CLI tokens are obtained via `anthropic auth login`
- CLI tokens have NO restrictions on usage
- They work for any application, not just Claude Code

**Alternative:**
- You can also use standard API keys from console.anthropic.com
- These also have no restrictions

## Benefits vs Direct API Keys

### Why Use Proxy?

**Centralized Auth Management:**
- One place to manage all provider credentials
- Update auth without changing Swift code
- Support multiple clients with different permissions

**Session Persistence:**
- Automatic conversation history storage
- Resume sessions across app restarts
- SQLite database with full message history

**Multi-Provider Support:**
- Single codebase handles Anthropic, OpenAI, Gemini
- Unified API format across providers
- Easy provider switching

**Development Features:**
- Request/response logging
- Token usage tracking
- Error handling and retry logic

### Why NOT Use Proxy?

**If you prefer simplicity:**
```swift
// Direct API key - simpler, no proxy needed
let model = AnthropicLanguageModel(
    apiKey: ProcessInfo.processInfo.environment["ANTHROPIC_API_KEY"]!,
    model: "claude-sonnet-4-5-20250929"
)
```

**Trade-offs:**
- ✅ Simpler setup (no proxy needed)
- ✅ One less moving part
- ❌ No session persistence
- ❌ Auth management in app code
- ❌ Harder to support multiple providers

## Configuration

### Proxy Settings

Edit `proxy/.env`:

```bash
# Server settings
PORT=3000
HOST=127.0.0.1

# Provider API keys (optional if using CLI auth)
ANTHROPIC_API_KEY=sk-ant-...
OPENAI_API_KEY=sk-...
GEMINI_API_KEY=...

# Session storage
DATABASE_PATH=./data/sessions.db

# Logging
LOG_LEVEL=INFO
```

### Menu Bar App Settings

The SwiftUI app manages the Python proxy lifecycle:

- **Auto-start:** Launch proxy when app opens (configurable)
- **Status indicator:** Green (running) / Red (stopped)
- **Port detection:** Auto-detects if port 3000 is available
- **Error handling:** Shows alerts for Python/uv missing

## Advanced Usage

### Multiple Routes

Register different routes for different use cases:

```bash
# Production route with API key
curl -X POST http://localhost:3000/register_route \
  -H "Content-Type: application/json" \
  -d '{
    "provider": "anthropic",
    "credential": "sk-ant-prod-...",
    "credential_type": "api_key"
  }'
# Returns: {"token": "prod-token-123"}

# Development route with different key
curl -X POST http://localhost:3000/register_route \
  -H "Content-Type: application/json" \
  -d '{
    "provider": "anthropic",
    "credential": "sk-ant-dev-...",
    "credential_type": "api_key"
  }'
# Returns: {"token": "dev-token-456"}
```

Use different tokens in different environments:

```swift
#if DEBUG
let proxyToken = "dev-token-456"
#else
let proxyToken = "prod-token-123"
#endif

let model = AnthropicLanguageModel(
    baseURL: URL(string: "http://localhost:3000/v1/messages")!,
    apiKey: proxyToken,
    model: "claude-sonnet-4-5-20250929"
)
```

### Session History

Access conversation history:

```bash
# List all sessions
curl http://localhost:3000/sessions

# Get specific session
curl http://localhost:3000/sessions/{session_id}

# Get session messages
curl http://localhost:3000/sessions/{session_id}/messages
```

### OpenAI Support

```bash
# Register OpenAI route
curl -X POST http://localhost:3000/register_route \
  -H "Content-Type: application/json" \
  -d '{
    "provider": "openai",
    "credential_type": "cli"
  }'
```

```swift
let model = OpenAILanguageModel(
    baseURL: URL(string: "http://localhost:3000/v1/openai")!,
    apiKey: "your-openai-proxy-token",
    model: "gpt-4o-mini"
)
```

## Troubleshooting

### Proxy Won't Start

**Check Python/uv installation:**
```bash
which python3
which uv
```

**Install if missing:**
```bash
brew install python uv
```

**Check port availability:**
```bash
lsof -i :3000
```

If port 3000 is in use, change PORT in `proxy/.env`

### Authentication Fails

**Verify CLI tokens:**
```bash
# Anthropic
cat ~/.config/anthropic/credentials.json

# Should show access token and expiry
```

**Re-authenticate if expired:**
```bash
anthropic auth login
```

**Or use API keys in .env:**
```bash
cd proxy
nano .env
# Add: ANTHROPIC_API_KEY=sk-ant-...
```

### API Calls Fail

**Check proxy is running:**
```bash
curl http://localhost:3000/health
# Should return: {"status": "ok"}
```

**Verify route exists:**
```bash
curl http://localhost:3000/routes
# Should list your registered routes
```

**Check proxy logs:**
```bash
# In menu bar app, click "View Logs"
# Or manually:
tail -f proxy/logs/proxy.log
```

### Menu Bar App Issues

**App won't build:**
```bash
# Install Xcode Command Line Tools
xcode-select --install

# Clean and rebuild
make clean
make build
```

**Can't find uv:**
```bash
# Add to PATH
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.zshrc
source ~/.zshrc
```

## Project Structure

```
Examples/ProxyManager/
├── README_ANYLANGUAGEMODEL.md  # This file
├── README.md                    # Original ProxyManager docs
├── QUICKSTART.md               # Quick setup guide
├── ARCHITECTURE.md             # Detailed architecture
├── build.sh                    # Build script
├── run-menu-bar-app.sh        # Launch script
├── Makefile                    # Build automation
├── project.yml                # XcodeGen config
├── Sources/                   # Swift app source
│   ├── ProxyManager/
│   │   ├── App.swift          # Main app entry
│   │   ├── ContentView.swift  # Menu bar UI
│   │   ├── ProxyManager.swift # Proxy lifecycle
│   │   └── ...
│   └── ...
└── proxy/                     # Python proxy server
    ├── src/
    │   ├── proxy_server.py    # Main server
    │   ├── route_registry.py  # Token routing
    │   ├── oauth_bridge.py    # OAuth handling
    │   ├── provider_adapters.py # Provider API adapters
    │   └── ...
    ├── pyproject.toml         # Python dependencies
    └── .env.example           # Config template
```

## Examples

### Basic Usage

```swift
import AnyLanguageModel

// 1. Start ProxyManager (menu bar app)
// 2. Register route via curl (see Quick Start)
// 3. Use proxy in your code:

let model = AnthropicLanguageModel(
    baseURL: URL(string: "http://localhost:3000/v1/messages")!,
    apiKey: "your-proxy-token",
    model: "claude-sonnet-4-5-20250929"
)

let session = LanguageModelSession(model: model)
let response = try await session.respond {
    Prompt("Explain quantum computing in simple terms")
}

print(response.content)
```

### With Streaming

```swift
let model = AnthropicLanguageModel(
    baseURL: URL(string: "http://localhost:3000/v1/messages")!,
    apiKey: "your-proxy-token",
    model: "claude-sonnet-4-5-20250929"
)

let session = LanguageModelSession(model: model)

for try await chunk in session.stream {
    Prompt("Write a short story about a robot")
} {
    print(chunk.content, terminator: "")
}
```

### With Tools

```swift
struct WeatherTool: Tool {
    let name = "get_weather"
    let description = "Get weather for a city"

    @Generable
    struct Arguments {
        var city: String
    }

    func call(arguments: Arguments) async throws -> String {
        "The weather in \(arguments.city) is sunny, 72°F"
    }
}

let model = AnthropicLanguageModel(
    baseURL: URL(string: "http://localhost:3000/v1/messages")!,
    apiKey: "your-proxy-token",
    model: "claude-sonnet-4-5-20250929"
)

let session = LanguageModelSession(model: model, tools: [WeatherTool()])
let response = try await session.respond {
    Prompt("What's the weather in San Francisco?")
}

print(response.content)
```

## Development

### Building from Source

```bash
# Clone or navigate to AnyLanguageModel
cd Examples/ProxyManager

# Install Python dependencies
cd proxy
uv sync
cd ..

# Build macOS app
make build

# Run in development mode
make run
```

### Running Tests

```bash
# Test proxy server
cd proxy
uv run pytest

# Test Swift app (requires Xcode)
cd ..
xcodebuild test -scheme ProxyManager
```

### Making Changes

**To modify the proxy:**
- Edit files in `proxy/src/`
- Restart proxy via menu bar app
- Changes take effect immediately (Python)

**To modify the menu bar app:**
- Edit files in `Sources/`
- Run `make build` to rebuild
- Changes require app restart

## FAQ

**Q: Do I need this proxy to use AnyLanguageModel?**
A: No. You can use API keys directly. The proxy is optional and solves specific problems (OAuth restrictions, centralized auth, session history).

**Q: Does this work on iOS?**
A: The menu bar app is macOS only. The proxy can run on any platform (macOS/Linux/Windows) and iOS apps can connect to it over the network.

**Q: Is this secure?**
A: The proxy runs on localhost by default (127.0.0.1:3000), so only local apps can access it. For network access, add authentication and use HTTPS.

**Q: What about the OAuth tokens from AnyLanguageModel?**
A: You can register OAuth tokens with the proxy, but they'll have the same "Claude Code only" restriction. Better to use CLI tokens or API keys.

**Q: Can multiple apps use the same proxy?**
A: Yes! Register a route for each app/use-case and give each its own proxy token.

**Q: How do I update the proxy?**
A: ```bash
cd proxy
uv sync --upgrade
```

## Related Documentation

- `README.md` - Original ProxyManager documentation
- `QUICKSTART.md` - Fast setup guide
- `ARCHITECTURE.md` - Detailed technical architecture
- `INSTALLATION.md` - Installation troubleshooting
- `../../proposals/ai-gateway-integration/OAUTH_FINDINGS.md` - OAuth investigation results

## Next Steps

1. **Start the proxy**: `./run-menu-bar-app.sh`
2. **Register a route**: See Quick Start section
3. **Update your Swift code**: Use proxy URL and token
4. **Enjoy bypass OAuth restrictions**! ✅

---

**Note:** This proxy is a standalone tool. You can use it with AnyLanguageModel, but it's not required. For simple use cases, direct API keys are easier.
