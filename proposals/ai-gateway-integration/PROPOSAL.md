# OAuth Integration Proposal for AnyLanguageModel

## Overview

Integrate OAuth authentication from the ai-gateway project into AnyLanguageModel to provide a seamless developer experience for authenticating with Anthropic and OpenAI. This replaces the need for managing API keys through environment variables or hardcoded strings.

## Goals

1. **OAuth Flow**: Support PKCE OAuth 2.0 flows for Anthropic and OpenAI
2. **Local Callback Server**: Use Swift-based localhost server to capture OAuth callbacks (port 52819 for Anthropic, 1455 for OpenAI)
3. **Keychain Storage**: Store OAuth access tokens securely in the device keychain
4. **Token Management**: Handle token refresh and expiry automatically
5. **Direct API Calls**: Continue calling provider APIs directly with OAuth access tokens (no proxy routing)
6. **Optional Feature**: Existing API key-based auth continues to work

## Non-Goals

- Routing through AI Gateway proxy server
- Using Anthropic to control/manage other providers
- Multi-model orchestration or intelligent routing
- Any changes to existing API request/response patterns

## Your Questions Answered

### 1) What will be on the provider screen?
**Two providers with OAuth flows:**
- **Anthropic (Claude)**: OAuth with localhost:52819 callback
- **OpenAI (GPT)**: OAuth with localhost:1455 callback

The UI will show:
- Provider connection status (Connected/Not Connected)
- "Connect" button triggering OAuth flow
- Connected account info (email, organization)
- "Disconnect" button to revoke and clear tokens

### 2) Will this support spinning up the local Swift server to handle callbacks?
**Yes!** We'll port `LocalOAuthServer` from ai-gateway:
- Already implemented in Swift using `Network` framework
- Listens on provider-specific ports (52819/1455)
- Handles one OAuth callback, then shuts down
- Returns beautiful success/error HTML pages
- Validates authorization codes and state parameters

### 3) Should we incorporate Ollama flow?
**Future Phase**: Ollama doesn't use OAuth (just localhost connections). Keep the proposal focused on OAuth for now:
- Phase 1: Anthropic + OpenAI OAuth
- Phase 2 (Future): Ollama connectivity (no auth needed, just baseURL)

### 4) Will this work with all supported provider models using the OAuth access token?
**Yes!** The OAuth token replaces the API key in the Authorization header:

**Current (API Key)**:
```swift
// Anthropic
headers["x-api-key"] = apiKey

// OpenAI
headers["Authorization"] = "Bearer \(apiKey)"
```

**With OAuth**:
```swift
// Anthropic (uses access_token in x-api-key header)
headers["x-api-key"] = oauthAccessToken

// OpenAI (uses access_token in Bearer token)
headers["Authorization"] = "Bearer \(oauthAccessToken)"
```

The token is used identically to an API key - no changes to request/response handling needed.

## Current State

### Anthropic Authentication (AnyLanguageModel)
```swift
// Location: Sources/AnyLanguageModel/Models/AnthropicLanguageModel.swift:69
let model = AnthropicLanguageModel(
    apiKey: ProcessInfo.processInfo.environment["ANTHROPIC_API_KEY"]!,
    model: "claude-sonnet-4-5-20250929"
)
```

Uses: `tokenProvider: @Sendable () -> String` at line 45

### OpenAI Authentication (AnyLanguageModel)
```swift
// Location: Sources/AnyLanguageModel/Models/OpenAILanguageModel.swift:61
let model = OpenAILanguageModel(
    apiKey: ProcessInfo.processInfo.environment["OPENAI_API_KEY"]!,
    model: "gpt-4o-mini"
)
```

Uses: `tokenProvider: @Sendable () -> String` at line 41

### OAuth Implementation (ai-gateway)
The ai-gateway already has a complete OAuth implementation we can leverage:

**LocalOAuthServer** (`/Users/danielraffel/Code/ai-gateway/swift/AIKit/Sources/AIKit/OAuth/LocalOAuthServer.swift`):
- Swift actor using `Network` framework
- Starts localhost server on provider-specific port
- Handles ONE OAuth callback
- Validates code/state parameters
- Beautiful HTML success/error pages
- Auto-shuts down after callback

**ProviderOAuthConfig** (`/Users/danielraffel/Code/ai-gateway/swift/AIKit/Sources/AIKit/OAuth/ProviderOAuthConfig.swift`):
- Pre-configured OAuth settings for each provider
- Anthropic: port 52819, PKCE required
- OpenAI: port 1455, PKCE required
- Client IDs already registered

**KeychainStore** (`/Users/danielraffel/Code/ai-gateway/swift/AIKit/Sources/AIKit/Auth/KeychainStore.swift`):
- Secure token storage with keychain access groups
- Multi-provider support
- Token retrieval, storage, deletion
- Expiry checking

**OAuthModels** (`/Users/danielraffel/Code/ai-gateway/swift/AIKit/Sources/AIKit/OAuth/OAuthModels.swift`):
- `OAuthTokens` with access/refresh tokens
- Token expiry tracking (`isExpired`, `willExpireSoon`)
- Organization and account metadata

## Proposed Solution

### Architecture Overview

```
┌─────────────────────────────────────────────────────────┐
│              Your Swift Application                      │
│           (iOS/macOS/visionOS app)                      │
└────────────────────────┬────────────────────────────────┘
                         │
                         │ Initialize Model
                         ▼
         ┌───────────────────────────────┐
         │    AnyLanguageModel           │
         │  (with OAuth extensions)      │
         └───────┬───────────────────────┘
                 │
        ┌────────┴─────────┐
        │                  │
        ▼                  ▼
┌──────────────┐   ┌──────────────┐
│ OAuth Flow   │   │   Keychain   │
│ (First Time) │   │  (Cached)    │
└──────┬───────┘   └──────┬───────┘
       │                  │
       ▼                  │
┌────────────────────────────┐
│  LocalOAuthServer          │
│  (Swift localhost server)  │
│  Port: 52819 (Anthropic)   │
│        1455 (OpenAI)       │
└──────┬─────────────────────┘
       │
       │ Callback with code
       ▼
┌────────────────────────────┐
│  Token Exchange            │
│  code → access_token       │
└──────┬─────────────────────┘
       │
       ▼
┌────────────────────────────┐
│  Store in Keychain         │
└────────────────────────────┘
       │
       └──────────────┐
                      ▼
              ┌──────────────────────┐
              │  API Calls with      │
              │  OAuth Access Token  │
              │                      │
              │  Anthropic/OpenAI    │
              │  Direct APIs         │
              └──────────────────────┘
```

### Phase 1: Port Core OAuth Infrastructure

#### 1.1 Port OAuth Models
**New File**: `Sources/AnyLanguageModel/Auth/OAuthModels.swift`

Port from ai-gateway:
```swift
public struct OAuthTokens: Codable {
    public let accessToken: String
    public let refreshToken: String?
    public let expiresIn: Int?
    public let receivedAt: Date

    public var isExpired: Bool { /* check expiry */ }
    public func willExpireSoon(threshold: TimeInterval = 600) -> Bool
}

public enum OAuthError: LocalizedError {
    case providerNotSupported(String)
    case authenticationFailed(String)
    case networkError(Error)
    case cancelled
}
```

#### 1.2 Port LocalOAuthServer
**New File**: `Sources/AnyLanguageModel/Auth/LocalOAuthServer.swift`

Port the complete implementation from ai-gateway (445 lines):
- Actor-based with `Network` framework
- Provider-specific port handling
- Authorization code validation
- Beautiful HTML success/error pages
- Auto-shutdown after callback

#### 1.3 Port Provider OAuth Configurations
**New File**: `Sources/AnyLanguageModel/Auth/ProviderOAuthConfig.swift`

```swift
public struct ProviderOAuthConfig {
    let clientId: String
    let authURL: String
    let tokenURL: String
    let scopes: [String]
    let requiresPKCE: Bool
    let callbackURL: String
    let callbackScheme: String
}

public struct ProviderOAuthConfigs {
    public static let anthropic = ProviderOAuthConfig(
        clientId: "9d1c250a-e61b-44d9-88ed-5944d1962f5e",
        authURL: "https://claude.ai/oauth/authorize",
        tokenURL: "https://console.anthropic.com/v1/oauth/token",
        scopes: ["org:create_api_key", "user:profile", "user:inference"],
        requiresPKCE: true,
        callbackURL: "http://localhost:52819/callback",
        callbackScheme: "http"
    )

    public static let openai = ProviderOAuthConfig(
        clientId: "app_EMoamEEZ73f0CkXaXp7hrann",
        authURL: "https://auth.openai.com/oauth/authorize",
        tokenURL: "https://auth.openai.com/oauth/token",
        scopes: ["openid", "email", "profile", "offline_access"],
        requiresPKCE: true,
        callbackURL: "http://localhost:1455/auth/callback",
        callbackScheme: "http"
    )
}
```

#### 1.4 Port PKCE Helper
**New File**: `Sources/AnyLanguageModel/Auth/PKCEHelper.swift`

Port PKCE implementation for OAuth security:
```swift
public struct PKCEHelper {
    public static func generateCodeVerifier() -> String
    public static func generateCodeChallenge(from verifier: String) -> String
}
```

#### 1.5 Port Keychain Storage
**New File**: `Sources/AnyLanguageModel/Auth/KeychainStore.swift`

Simplified version (we only need multi-provider support):
```swift
public actor KeychainStore {
    public enum Provider: String {
        case anthropic = "com.anylanguagemodel.anthropic"
        case openai = "com.anylanguagemodel.openai"
    }

    public func store(_ tokens: OAuthTokens, for provider: Provider) throws
    public func retrieve(for provider: Provider) throws -> OAuthTokens?
    public func delete(for provider: Provider) throws
    public func exists(for provider: Provider) -> Bool
}
```

#### 1.6 Create OAuth Handler
**New File**: `Sources/AnyLanguageModel/Auth/OAuthHandler.swift`

Main OAuth flow coordinator:
```swift
@MainActor
public class OAuthHandler: NSObject {
    private let logger: Logger

    public func authenticate(provider: String) async throws -> OAuthTokens {
        let config = try ProviderOAuthConfigs.config(for: provider)

        // 1. Generate PKCE codes
        let codeVerifier = PKCEHelper.generateCodeVerifier()
        let codeChallenge = PKCEHelper.generateCodeChallenge(from: codeVerifier)
        let state = UUID().uuidString

        // 2. Start local callback server
        let port = extractPort(from: config.callbackURL)
        let server = LocalOAuthServer(port: port, logger: logger)

        var authCode: String?
        var authState: String?

        try await server.start { code, state in
            authCode = code
            authState = state
        }

        // 3. Open browser for authorization
        let authURL = buildAuthURL(config: config,
                                   codeChallenge: codeChallenge,
                                   state: state)

        let session = ASWebAuthenticationSession(
            url: authURL,
            callbackURLScheme: config.callbackScheme
        ) { callbackURL, error in
            // Handled by LocalOAuthServer
        }

        session.presentationContextProvider = self
        session.prefersEphemeralWebBrowserSession = false
        session.start()

        // 4. Wait for callback (with timeout)
        // LocalOAuthServer will capture the code

        // 5. Validate state matches
        guard authState == state else {
            throw OAuthError.authenticationFailed("State mismatch")
        }

        // 6. Exchange code for tokens
        let tokens = try await exchangeCodeForTokens(
            code: authCode!,
            codeVerifier: codeVerifier,
            config: config
        )

        // 7. Store in keychain
        let keychain = KeychainStore()
        try await keychain.store(tokens, for: Provider(rawValue: provider)!)

        return tokens
    }

    private func exchangeCodeForTokens(code: String,
                                      codeVerifier: String,
                                      config: ProviderOAuthConfig) async throws -> OAuthTokens {
        // POST to token endpoint with code and PKCE verifier
    }
}
```

### Phase 2: Extend Language Models

#### 2.1 Extend AnthropicLanguageModel

Add new file: `Sources/AnyLanguageModel/Models/AnthropicLanguageModel+OAuth.swift`

```swift
extension AnthropicLanguageModel {
    /// Creates an Anthropic language model using OAuth authentication.
    ///
    /// On first call, this will:
    /// 1. Start a local OAuth callback server on port 52819
    /// 2. Open a browser for user authorization
    /// 3. Exchange the authorization code for an access token
    /// 4. Store the token securely in keychain
    ///
    /// On subsequent calls, it retrieves the cached token from keychain.
    ///
    /// ```swift
    /// // First time: triggers OAuth flow
    /// let model = try await AnthropicLanguageModel.withOAuth(
    ///     model: "claude-sonnet-4-5-20250929"
    /// )
    ///
    /// // Subsequent times: uses cached token
    /// let model = try await AnthropicLanguageModel.withOAuth(
    ///     model: "claude-sonnet-4-5-20250929"
    /// )
    /// ```
    ///
    /// - Parameters:
    ///   - model: The model identifier
    ///   - baseURL: The base URL for the API endpoint
    ///   - apiVersion: The API version to use
    ///   - betas: Optional beta version(s) of the API to use
    ///   - session: The URL session to use for network requests
    ///   - forceReauth: Force new OAuth flow even if token exists
    /// - Returns: Configured AnthropicLanguageModel
    /// - Throws: OAuthError if authentication fails
    @MainActor
    public static func withOAuth(
        model: String,
        baseURL: URL = defaultBaseURL,
        apiVersion: String = defaultAPIVersion,
        betas: [String]? = nil,
        session: URLSession = URLSession(configuration: .default),
        forceReauth: Bool = false
    ) async throws -> AnthropicLanguageModel {
        let keychain = KeychainStore()
        let provider = KeychainStore.Provider.anthropic

        // Check for existing valid token
        if !forceReauth,
           let tokens = try await keychain.retrieve(for: provider),
           !tokens.isExpired {
            // Use cached token
            return AnthropicLanguageModel(
                baseURL: baseURL,
                apiKey: tokens.accessToken,
                apiVersion: apiVersion,
                betas: betas,
                model: model,
                session: session
            )
        }

        // Need to authenticate
        let handler = OAuthHandler(logger: Logger(category: "OAuth"))
        let tokens = try await handler.authenticate(provider: "anthropic")

        return AnthropicLanguageModel(
            baseURL: baseURL,
            apiKey: tokens.accessToken,
            apiVersion: apiVersion,
            betas: betas,
            model: model,
            session: session
        )
    }

    /// Disconnect OAuth session and clear stored tokens
    public static func disconnectOAuth() async throws {
        let keychain = KeychainStore()
        try await keychain.delete(for: .anthropic)
    }
}
```

#### 2.2 Extend OpenAILanguageModel

Add new file: `Sources/AnyLanguageModel/Models/OpenAILanguageModel+OAuth.swift`

Same pattern as Anthropic extension, using port 1455 and OpenAI-specific config.

### Phase 3: Provider Management UI (Optional)

#### 3.1 SwiftUI Provider View

**New File**: `Sources/AnyLanguageModel/UI/ProvidersView.swift`

Simple SwiftUI view for managing OAuth connections:

```swift
@available(macOS 13.0, iOS 16.0, *)
public struct ProvidersView: View {
    @StateObject private var viewModel = ProvidersViewModel()

    public var body: some View {
        List {
            Section("AI Providers") {
                ProviderRow(
                    name: "Anthropic",
                    icon: "brain.head.profile",
                    isConnected: viewModel.isAnthropicConnected,
                    onConnect: { await viewModel.connectAnthropic() },
                    onDisconnect: { await viewModel.disconnectAnthropic() }
                )

                ProviderRow(
                    name: "OpenAI",
                    icon: "cpu",
                    isConnected: viewModel.isOpenAIConnected,
                    onConnect: { await viewModel.connectOpenAI() },
                    onDisconnect: { await viewModel.disconnectOpenAI() }
                )
            }
        }
        .navigationTitle("Providers")
    }
}

struct ProviderRow: View {
    let name: String
    let icon: String
    let isConnected: Bool
    let onConnect: () async -> Void
    let onDisconnect: () async -> Void

    var body: some View {
        HStack {
            Image(systemName: icon)
                .foregroundColor(.blue)

            VStack(alignment: .leading) {
                Text(name)
                    .font(.headline)

                if isConnected {
                    Text("Connected")
                        .font(.caption)
                        .foregroundColor(.green)
                } else {
                    Text("Not connected")
                        .font(.caption)
                        .foregroundColor(.secondary)
                }
            }

            Spacer()

            if isConnected {
                Button("Disconnect", action: { Task { await onDisconnect() } })
                    .buttonStyle(.bordered)
            } else {
                Button("Connect", action: { Task { await onConnect() } })
                    .buttonStyle(.borderedProminent)
            }
        }
    }
}
```

### Phase 4: Documentation & Examples

#### 4.1 Update README.md

Add OAuth section after existing provider documentation:

```markdown
### Authentication Methods

#### OAuth (Recommended)

For the best developer experience, use OAuth to authenticate:

**Anthropic with OAuth:**
```swift
import AnyLanguageModel

// First time: opens browser for authorization
let model = try await AnthropicLanguageModel.withOAuth(
    model: "claude-sonnet-4-5-20250929"
)

let session = LanguageModelSession(model: model)
let response = try await session.respond {
    Prompt("What's the weather like?")
}

// Subsequent uses: retrieves cached token
let model = try await AnthropicLanguageModel.withOAuth(
    model: "claude-sonnet-4-5-20250929"
)
```

**OpenAI with OAuth:**
```swift
let model = try await OpenAILanguageModel.withOAuth(
    model: "gpt-4o-mini"
)
```

**Benefits:**
- ✅ No API keys in code or environment variables
- ✅ Tokens stored securely in keychain
- ✅ Automatic token caching and reuse
- ✅ Works across debug/release builds
- ✅ Organization-scoped access (Anthropic)

**How it works:**
1. First run opens browser for authorization
2. Local server captures OAuth callback (port 52819/1455)
3. Access token stored in system keychain
4. Subsequent runs use cached token automatically

#### API Keys (Legacy)

The traditional approach continues to work:

```swift
let model = AnthropicLanguageModel(
    apiKey: ProcessInfo.processInfo.environment["ANTHROPIC_API_KEY"]!,
    model: "claude-sonnet-4-5-20250929"
)
```
```

#### 4.2 Create OAuth Setup Guide

**New File**: `proposals/ai-gateway-integration/OAUTH_GUIDE.md`

Detailed guide covering:
- How OAuth flow works
- What happens behind the scenes
- Token management
- Force re-authentication
- Disconnecting providers
- Troubleshooting common issues

## Implementation Plan

### Phase 1: Core OAuth Infrastructure (2-3 days)
- [x] Port OAuthModels from ai-gateway
- [x] Port LocalOAuthServer (Network framework)
- [x] Port ProviderOAuthConfig with registered client IDs
- [x] Port PKCEHelper for secure OAuth
- [x] Port KeychainStore (simplified for our use case)
- [x] Create OAuthHandler coordinator
- [x] Unit tests for each component

### Phase 2: Model Extensions (1-2 days)
- [x] Add `AnthropicLanguageModel.withOAuth()` static method
- [x] Add `OpenAILanguageModel.withOAuth()` static method
- [x] Add disconnect methods
- [x] Integration tests with real OAuth flows

### Phase 3: Provider UI (1 day) - Optional
- [ ] Create ProvidersView SwiftUI component
- [ ] Create ProvidersViewModel
- [ ] Add to example app

### Phase 4: Documentation (1 day)
- [ ] Update README with OAuth examples
- [ ] Create OAuth setup guide
- [ ] Add inline documentation
- [ ] Create example project

### Phase 5: Testing & Polish (1 day)
- [ ] Manual testing on iOS, macOS, visionOS
- [ ] Test token expiry handling
- [ ] Test force re-auth
- [ ] Verify existing API key approach still works

**Total Estimate**: 6-8 days

## Branch Strategy

```bash
git checkout -b feature/oauth-integration
```

## File Structure

```
Sources/AnyLanguageModel/
├── Auth/
│   ├── OAuthModels.swift (ported from ai-gateway)
│   ├── OAuthError.swift
│   ├── LocalOAuthServer.swift (ported from ai-gateway)
│   ├── ProviderOAuthConfig.swift (ported from ai-gateway)
│   ├── PKCEHelper.swift (ported from ai-gateway)
│   ├── KeychainStore.swift (simplified from ai-gateway)
│   ├── OAuthHandler.swift (new coordinator)
│   └── Logger.swift (minimal logging utility)
├── Models/
│   ├── AnthropicLanguageModel.swift (existing)
│   ├── AnthropicLanguageModel+OAuth.swift (new extension)
│   ├── OpenAILanguageModel.swift (existing)
│   └── OpenAILanguageModel+OAuth.swift (new extension)
├── UI/ (optional)
│   ├── ProvidersView.swift
│   └── ProvidersViewModel.swift

Tests/AnyLanguageModelTests/
├── Auth/
│   ├── OAuthModelsTests.swift
│   ├── LocalOAuthServerTests.swift
│   ├── PKCEHelperTests.swift
│   ├── KeychainStoreTests.swift
│   └── OAuthHandlerTests.swift
├── Integration/
│   ├── AnthropicOAuthIntegrationTests.swift
│   └── OpenAIOAuthIntegrationTests.swift

proposals/ai-gateway-integration/
├── PROPOSAL.md (this file)
├── IMPLEMENTATION.md (detailed steps)
└── OAUTH_GUIDE.md (user documentation)
```

## Token Usage Flow

### How OAuth Tokens Replace API Keys

**Anthropic API**:
- Uses `x-api-key` header
- OAuth access token goes directly in this header
- No changes to request/response handling needed

```swift
// Before (API key)
headers["x-api-key"] = "sk-ant-api03-..."

// After (OAuth)
headers["x-api-key"] = oauthTokens.accessToken
```

**OpenAI API**:
- Uses `Authorization: Bearer` header
- OAuth access token replaces API key in Bearer token
- No changes to request/response handling needed

```swift
// Before (API key)
headers["Authorization"] = "Bearer sk-..."

// After (OAuth)
headers["Authorization"] = "Bearer \(oauthTokens.accessToken)"
```

The beauty of this approach: **The token is used identically to an API key**. The provider APIs accept OAuth access tokens in the same headers they use for API keys.

## Security Considerations

1. **PKCE Required**: Both providers require PKCE for security
2. **Keychain Storage**: Tokens stored with `kSecAttrAccessibleAfterFirstUnlock`
3. **App Sandboxing**: Each app has isolated keychain access
4. **Localhost Server**: Only accepts ONE callback, then shuts down
5. **State Validation**: Prevents CSRF attacks
6. **No Proxy Required**: OAuth happens directly between app and provider
7. **Token Expiry**: Automatic checking via `OAuthTokens.isExpired`

## Testing Strategy

1. **Unit Tests**: Each OAuth component in isolation
2. **Integration Tests**: Full OAuth flow with real providers (in CI with secrets)
3. **Manual Tests**:
   - First-time auth on iOS
   - First-time auth on macOS
   - Cached token retrieval
   - Token expiry handling
   - Force re-authentication
   - Disconnect and reconnect
4. **Regression Tests**: Verify existing API key approach still works

## Migration Path

**No breaking changes**. This is purely additive:

```swift
// ✅ Old API key approach continues to work
let model = AnthropicLanguageModel(
    apiKey: "sk-ant-...",
    model: "claude-sonnet-4-5-20250929"
)

// ✅ New OAuth approach available
let model = try await AnthropicLanguageModel.withOAuth(
    model: "claude-sonnet-4-5-20250929"
)
```

Developers can:
- Use OAuth for their apps
- Use API keys for CI/CD or automated testing
- Mix both approaches in the same codebase
- Migrate gradually

## Future Enhancements

### Phase 2 (Future)
- [ ] Ollama support (no OAuth, just baseURL configuration)
- [ ] Token refresh handling
- [ ] Biometric authentication requirement
- [ ] Multi-account support
- [ ] Settings app integration
- [ ] iCloud Keychain sync option

### Phase 3 (Future)
- [ ] Google/Gemini OAuth support
- [ ] xAI OAuth support (when available)
- [ ] Organization management UI
- [ ] Usage tracking per organization

## Success Criteria

- [ ] OAuth flow works on iOS, macOS, visionOS
- [ ] Tokens stored and retrieved from keychain successfully
- [ ] LocalOAuthServer handles callbacks correctly
- [ ] Access tokens work with provider APIs identically to API keys
- [ ] Existing API key tests pass without modification
- [ ] New OAuth integration tests pass
- [ ] Documentation is clear and comprehensive
- [ ] No breaking changes to existing API
- [ ] Zero dependencies added (uses system frameworks only)

## Key Differences from Original Proposal

1. **Local Server**: Uses Swift `Network` framework (not proxy)
2. **OAuth Tokens**: Access tokens replace API keys in same headers
3. **No Proxy**: Direct API calls to Anthropic/OpenAI
4. **Ported Code**: Leverages battle-tested ai-gateway implementation
5. **Provider Ports**: 52819 (Anthropic), 1455 (OpenAI)
6. **PKCE Required**: Both providers require code challenge/verifier
