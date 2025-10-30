# OAuth Authentication Guide for AnyLanguageModel

This guide explains how to use OAuth authentication with Anthropic and OpenAI providers in AnyLanguageModel, a Swift package for working with AI language models.

## Table of Contents

1. [Overview](#overview)
2. [OAuth Flow](#oauth-flow)
3. [Getting Started](#getting-started)
4. [Token Management](#token-management)
5. [Disconnecting and Reconnecting](#disconnecting-and-reconnecting)
6. [Force Re-authentication](#force-re-authentication)
7. [Troubleshooting](#troubleshooting)
8. [Security Considerations](#security-considerations)
9. [FAQ](#faq)

---

## Overview

### What is OAuth?

OAuth (Open Authorization) is an industry-standard protocol for secure authorization. Instead of sharing your API key directly, OAuth allows applications to access your AI provider account with specific, limited permissions through short-lived access tokens.

### Why OAuth is Better Than API Keys

**Traditional API Key Approach:**
```swift
// ❌ API key hardcoded or stored in environment variables
let model = AnthropicLanguageModel(
    apiKey: "sk-ant-api03-...",  // Exposed in code
    model: "claude-sonnet-4-5-20250929"
)
```

**OAuth Approach:**
```swift
// ✅ No API keys in code - secure token management
let model = try await AnthropicLanguageModel.withOAuth(
    model: "claude-sonnet-4-5-20250929"
)
```

**Benefits of OAuth:**

- **No Exposed API Keys**: API keys never appear in your source code or environment variables
- **Secure Storage**: Access tokens are stored in the system keychain with encryption
- **Automatic Token Management**: Tokens are cached and reused automatically across sessions
- **Organization Scoping**: For Anthropic, tokens are scoped to specific organizations
- **Refresh Support**: Supports refresh tokens for extended access without re-authentication
- **Easy Revocation**: Disconnect and revoke access at any time through the provider's dashboard
- **Works Everywhere**: Functions consistently across debug/release builds and different machines

---

## OAuth Flow

### How OAuth Works Step-by-Step

#### First-Time Authentication

1. **Initiate OAuth Flow**
   ```swift
   let model = try await AnthropicLanguageModel.withOAuth(
       model: "claude-sonnet-4-5-20250929"
   )
   ```

2. **Local Server Starts**
   - AnyLanguageModel starts a local HTTP server on a specific port:
     - Anthropic: port `52819`
     - OpenAI: port `1455`
   - This server listens for the OAuth callback

3. **Browser Opens**
   - Your default browser opens to the provider's authorization page:
     - Anthropic: `https://claude.ai/oauth/authorize`
     - OpenAI: `https://auth.openai.com/oauth/authorize`

4. **User Authorizes**
   - You review the requested permissions (scopes)
   - Sign in to your account if needed
   - Approve the authorization request

5. **Callback Received**
   - The provider redirects to `http://localhost:PORT/callback` with an authorization code
   - The local server captures the callback with the code

6. **Token Exchange**
   - AnyLanguageModel exchanges the authorization code for access tokens
   - Uses PKCE (Proof Key for Code Exchange) for added security

7. **Token Storage**
   - Access token stored securely in macOS/iOS keychain
   - Keychain identifier: `com.anylanguagemodel.{provider}.oauth.token`
   - Tokens persist across app restarts

8. **Success**
   - Browser displays success page
   - Model is ready to use with valid credentials

#### Subsequent Usage

```swift
// Subsequent runs - no browser opening needed
let model = try await AnthropicLanguageModel.withOAuth(
    model: "claude-sonnet-4-5-20250929"
)
// ✅ Uses cached token from keychain automatically
```

### Provider-Specific Details

#### Anthropic OAuth

**Scopes requested:**
- `org:create_api_key` - Create API keys for your organization
- `user:profile` - Access your profile information
- `user:inference` - Use Claude models for inference

**Configuration:**
- Client ID: `9d1c250a-e61b-44d9-88ed-5944d1962f5e`
- Callback port: `52819`
- Callback URL: `http://localhost:52819/callback`
- Uses PKCE: Yes

**Organization Support:**
The token response includes organization information:
```swift
// Access organization details (if needed)
let tokens = try await oauthHandler.authenticate(provider: "anthropic")
print(tokens.organization?.name)  // Your organization name
print(tokens.organization?.uuid)  // Organization UUID
```

#### OpenAI OAuth

**Scopes requested:**
- `openid` - Authentication identifier
- `email` - Access to email address
- `profile` - Access to profile information
- `offline_access` - Refresh token support for extended access

**Configuration:**
- Client ID: `app_EMoamEEZ73f0CkXaXp7hrann`
- Callback port: `1455`
- Callback URL: `http://localhost:1455/auth/callback`
- Uses PKCE: Yes

---

## Getting Started

### Installation

Ensure you have AnyLanguageModel added to your `Package.swift`:

```swift
dependencies: [
    .package(url: "https://github.com/mattt/AnyLanguageModel.git", from: "0.2.0")
]
```

### First-Time Setup

#### Anthropic (Claude)

```swift
import AnyLanguageModel

// First time: opens browser for authorization
let model = try await AnthropicLanguageModel.withOAuth(
    model: "claude-sonnet-4-5-20250929"
)

let session = LanguageModelSession(model: model)
let response = try await session.respond {
    Prompt("What is the capital of France?")
}

print(response.content)
```

#### OpenAI (GPT)

```swift
import AnyLanguageModel

// First time: opens browser for authorization
let model = try await OpenAILanguageModel.withOAuth(
    model: "gpt-4o-mini"
)

let session = LanguageModelSession(model: model)
let response = try await session.respond {
    Prompt("Write a haiku about Swift programming")
}

print(response.content)
```

### What Happens During First Run

1. **Browser Window Opens**
   - You'll see your default browser open to the provider's login page
   - Sign in if you're not already logged in

2. **Authorization Screen**
   - Review the requested permissions
   - Click "Allow" or "Authorize" to grant access

3. **Success Page**
   - After authorization, you'll see a success page in the browser
   - Safe to close the browser window (or it closes automatically)

4. **Token Cached**
   - The access token is now stored in your keychain
   - Future runs will use the cached token without opening the browser

### Usage Examples

#### Basic Request

```swift
let model = try await AnthropicLanguageModel.withOAuth(
    model: "claude-sonnet-4-5-20250929"
)

let session = LanguageModelSession(model: model)
let response = try await session.respond {
    Prompt("Explain quantum entanglement in simple terms")
}

print(response.content)
```

#### Streaming Response

```swift
let model = try await OpenAILanguageModel.withOAuth(
    model: "gpt-4o-mini"
)

let session = LanguageModelSession(model: model)

for try await chunk in session.stream {
    Prompt("Write a story about a robot learning to paint")
} {
    print(chunk.content, terminator: "")
}
```

#### Using Tools

```swift
struct WeatherTool: Tool {
    let name = "getWeather"
    let description = "Get current weather for a city"

    @Generable
    struct Arguments {
        @Guide(description: "The city name")
        var city: String
    }

    func call(arguments: Arguments) async throws -> String {
        "The weather in \(arguments.city) is sunny, 72°F"
    }
}

let model = try await AnthropicLanguageModel.withOAuth(
    model: "claude-sonnet-4-5-20250929"
)

let session = LanguageModelSession(model: model, tools: [WeatherTool()])
let response = try await session.respond {
    Prompt("What's the weather in San Francisco?")
}

print(response.content)
```

---

## Token Management

### How Tokens Are Stored

Tokens are stored in the macOS/iOS keychain with the following characteristics:

**Storage Location:**
- Service: `com.anylanguagemodel.{provider}.oauth.token`
- Account: `default`
- Access: Current application only
- Synchronized: No (stays on device)
- Protected: Yes (keychain encryption)

**Token Contents:**
```swift
struct OAuthTokens {
    let accessToken: String           // Bearer token for API requests
    let refreshToken: String?         // Token for refreshing access
    let expiresIn: Int?              // Seconds until expiration
    let tokenType: String?           // Usually "Bearer"
    let scope: String?               // Granted scopes
    let receivedAt: Date             // When token was obtained
    let organization: OrganizationInfo?  // Anthropic org info
    let account: AccountInfo?        // Account details
}
```

### Token Expiry

OAuth tokens have limited lifetimes for security:

**Check Token Status:**
```swift
let tokens = try await oauthHandler.authenticate(provider: "anthropic")

// Check if token is expired
if tokens.isExpired {
    print("Token is expired, re-authentication needed")
}

// Check if token will expire soon (within 10 minutes)
if tokens.willExpireSoon(threshold: 600) {
    print("Token will expire soon, consider refreshing")
}
```

**Automatic Handling:**
- AnyLanguageModel automatically detects expired tokens
- If a token is expired during API calls, you'll receive an authentication error
- Simply call `.withOAuth()` again to re-authenticate

### Token Caching

**How Caching Works:**

1. **First Call**: Token obtained from OAuth flow, stored in keychain
2. **Subsequent Calls**: Token retrieved from keychain (fast, no browser)
3. **Token Expired**: Re-authentication required (browser opens again)

**Cache Lifetime:**
- Tokens persist until explicitly removed or expired
- Survives app restarts and system reboots
- Isolated per provider (Anthropic and OpenAI tokens are separate)

**Manual Cache Management:**

```swift
import AnyLanguageModel

// Check if token exists in keychain
let keychainProvider = KeychainTokenProvider(provider: .anthropic)
do {
    let token = try await keychainProvider.retrieve()
    print("Token exists in keychain")
} catch KeychainError.notFound {
    print("No token in keychain")
}

// Remove token from keychain
try await keychainProvider.delete()
print("Token removed from keychain")
```

### Refresh Tokens

Some providers (like OpenAI) support refresh tokens for long-lived access:

**Benefits:**
- Access token can be refreshed without user interaction
- No browser window required for refresh
- Extended access without re-authorization

**How Refresh Works:**
```swift
// When access token expires, refresh automatically
let model = try await OpenAILanguageModel.withOAuth(
    model: "gpt-4o-mini"
)
// If access token is expired but refresh token exists,
// the token is refreshed automatically in the background
```

**Note:** Token refresh is handled automatically by AnyLanguageModel. You don't need to implement refresh logic manually.

---

## Disconnecting and Reconnecting

### Disconnect (Remove Access)

To disconnect your account and remove OAuth tokens:

```swift
import AnyLanguageModel

// Remove Anthropic token
let anthropicProvider = KeychainTokenProvider(provider: .anthropic)
try await anthropicProvider.delete()

// Remove OpenAI token
let openaiProvider = KeychainTokenProvider(provider: .openai)
try await openaiProvider.delete()

print("All OAuth tokens removed from keychain")
```

**What Happens After Disconnect:**
- Access token is removed from keychain
- Next OAuth call will open browser for re-authentication
- Existing models will fail with authentication errors

**Revoke Access on Provider Dashboard:**

In addition to removing the local token, you should revoke access on the provider's website:

**Anthropic:**
1. Visit https://console.anthropic.com/settings/keys
2. Find the connected application
3. Click "Revoke" to remove access

**OpenAI:**
1. Visit https://platform.openai.com/settings/organization/tokens
2. Find the connected application
3. Click "Revoke" to remove access

### Reconnect

After disconnecting, reconnect by calling `.withOAuth()` again:

```swift
// Browser will open for re-authorization
let model = try await AnthropicLanguageModel.withOAuth(
    model: "claude-sonnet-4-5-20250929"
)
// Follow the OAuth flow again
```

---

## Force Re-authentication

### When to Force Re-authentication

You may want to force re-authentication in these scenarios:

- **Token Expired**: Access token has expired
- **Permissions Changed**: You need different scopes/permissions
- **Organization Change**: Switch to a different organization (Anthropic)
- **Account Switch**: Switch to a different user account
- **Debugging**: Troubleshooting OAuth issues

### How to Force Re-authentication

**Method 1: Delete Cached Token**

```swift
// Remove existing token
let provider = KeychainTokenProvider(provider: .anthropic)
try await provider.delete()

// Next OAuth call will require re-authentication
let model = try await AnthropicLanguageModel.withOAuth(
    model: "claude-sonnet-4-5-20250929"
)
// Browser opens for fresh authorization
```

**Method 2: Use OAuth Handler Directly**

```swift
import AnyLanguageModel

@MainActor
func forceReauth() async throws {
    // Create OAuth handler
    let handler = OAuthHandler()

    // Delete existing token
    let provider = KeychainTokenProvider(provider: .anthropic)
    try await provider.delete()

    // Perform fresh OAuth flow
    let tokens = try await handler.authenticate(provider: "anthropic")

    // Store new token
    try await provider.store(token: tokens.accessToken)

    print("Re-authentication successful!")
}
```

**Method 3: Command-Line Tool**

For development/testing, create a command-line tool to clear tokens:

```swift
// clearTokens.swift
import AnyLanguageModel

@main
struct ClearTokens {
    static func main() async throws {
        let anthropicProvider = KeychainTokenProvider(provider: .anthropic)
        let openaiProvider = KeychainTokenProvider(provider: .openai)

        try await anthropicProvider.delete()
        try await openaiProvider.delete()

        print("All OAuth tokens cleared!")
    }
}
```

Run with: `swift run clearTokens`

---

## Troubleshooting

### Port Already in Use

**Problem:**
```
Failed to start local OAuth server: Port 52819 is unavailable
```

**Cause:**
- Another application is using the OAuth callback port
- Previous OAuth session didn't cleanly shut down

**Solution 1: Wait and Retry**
```swift
// The port should be released after a few seconds
try await Task.sleep(nanoseconds: 2_000_000_000)  // Wait 2 seconds
let model = try await AnthropicLanguageModel.withOAuth(
    model: "claude-sonnet-4-5-20250929"
)
```

**Solution 2: Kill Process Using Port**
```bash
# Find process using port 52819 (Anthropic)
lsof -ti:52819

# Kill the process
kill -9 $(lsof -ti:52819)
```

```bash
# Find process using port 1455 (OpenAI)
lsof -ti:1455

# Kill the process
kill -9 $(lsof -ti:1455)
```

**Solution 3: Restart Application**
- Close your application completely
- Wait 5-10 seconds
- Restart and try OAuth again

### Browser Not Opening

**Problem:**
Browser window doesn't open when starting OAuth flow.

**Cause:**
- Browser permissions issue
- Default browser not set
- Sandboxing restrictions

**Solution 1: Check Browser Permissions**
- macOS: System Settings → Privacy & Security → Automation
- Ensure your app has permission to control the browser

**Solution 2: Set Default Browser**
- Ensure you have a default web browser set
- macOS: System Settings → Desktop & Dock → Default web browser

**Solution 3: Manual Browser Opening**
If the browser doesn't open automatically, you can manually navigate to the authorization URL:

```swift
let handler = OAuthHandler()
let config = try ProviderOAuthConfigs.config(for: "anthropic")

// Print the authorization URL
print("Please open this URL in your browser:")
print(config.authURL)

// Continue with OAuth flow...
```

**Solution 4: Check Sandboxing**
If using App Sandbox, ensure you have the correct entitlements:

```xml
<!-- YourApp.entitlements -->
<key>com.apple.security.network.client</key>
<true/>
<key>com.apple.security.network.server</key>
<true/>
```

### Token Expired

**Problem:**
```
Authentication failed: Token has expired
```

**Cause:**
- Access token lifetime has elapsed
- Token was revoked on the provider's dashboard

**Solution:**
```swift
// Clear expired token and re-authenticate
let provider = KeychainTokenProvider(provider: .anthropic)
try await provider.delete()

let model = try await AnthropicLanguageModel.withOAuth(
    model: "claude-sonnet-4-5-20250929"
)
// Browser opens for fresh authorization
```

### State Mismatch Errors

**Problem:**
```
Authentication failed: State parameter mismatch
```

**Cause:**
- CSRF protection detected invalid state parameter
- Callback received from wrong OAuth session
- Network tampering attempt

**Solution 1: Retry OAuth Flow**
```swift
// State mismatch is a security check - retry to get new state
do {
    let model = try await AnthropicLanguageModel.withOAuth(
        model: "claude-sonnet-4-5-20250929"
    )
} catch {
    print("OAuth failed: \(error)")
    // Wait and retry
    try await Task.sleep(nanoseconds: 2_000_000_000)
    let model = try await AnthropicLanguageModel.withOAuth(
        model: "claude-sonnet-4-5-20250929"
    )
}
```

**Solution 2: Check for Multiple OAuth Sessions**
- Ensure you're not running multiple OAuth flows simultaneously
- Each OAuth flow generates a unique state parameter
- Only complete one authorization at a time

**Solution 3: Clear Cached Data**
```swift
// Clear keychain and start fresh
let provider = KeychainTokenProvider(provider: .anthropic)
try await provider.delete()

// Try OAuth again with clean state
let model = try await AnthropicLanguageModel.withOAuth(
    model: "claude-sonnet-4-5-20250929"
)
```

### Network Errors

**Problem:**
```
Network error: The Internet connection appears to be offline
```

**Cause:**
- No internet connection
- Firewall blocking OAuth requests
- Provider API is down

**Solution 1: Check Internet Connection**
```swift
import Network

let monitor = NWPathMonitor()
monitor.pathUpdateHandler = { path in
    if path.status == .satisfied {
        print("Internet connection available")
    } else {
        print("No internet connection")
    }
}
monitor.start(queue: DispatchQueue.global())
```

**Solution 2: Check Firewall/Proxy Settings**
- Ensure firewall allows outbound HTTPS connections
- Check if corporate proxy requires configuration
- Verify `localhost` connections are allowed

**Solution 3: Retry with Exponential Backoff**
```swift
func authenticateWithRetry(maxAttempts: Int = 3) async throws -> AnthropicLanguageModel {
    for attempt in 1...maxAttempts {
        do {
            return try await AnthropicLanguageModel.withOAuth(
                model: "claude-sonnet-4-5-20250929"
            )
        } catch {
            if attempt < maxAttempts {
                let delay = UInt64(pow(2.0, Double(attempt)) * 1_000_000_000)
                print("Attempt \(attempt) failed, retrying in \(delay / 1_000_000_000)s...")
                try await Task.sleep(nanoseconds: delay)
            } else {
                throw error
            }
        }
    }
    fatalError("Unreachable")
}
```

**Solution 4: Check Provider Status**
- Anthropic: https://status.anthropic.com
- OpenAI: https://status.openai.com

### Keychain Access Denied

**Problem:**
```
Failed to store token in keychain (status: -25243)
```

**Cause:**
- Application doesn't have keychain access
- Sandbox restrictions
- Keychain access group misconfiguration

**Solution 1: Add Keychain Entitlements**
```xml
<!-- YourApp.entitlements -->
<key>keychain-access-groups</key>
<array>
    <string>$(AppIdentifierPrefix)com.yourcompany.yourapp</string>
</array>
```

**Solution 2: Check Code Signing**
- Ensure your app is properly code-signed
- Ad-hoc signing may not work for keychain access

```bash
# Check code signing
codesign -dv --verbose=4 /path/to/YourApp.app
```

**Solution 3: Use Access Group**
```swift
// Specify keychain access group
let provider = KeychainTokenProvider(
    provider: .anthropic,
    accessGroup: "$(AppIdentifierPrefix)com.yourcompany.yourapp"
)
```

### OAuth Timeout

**Problem:**
OAuth flow times out after 5 minutes without completing.

**Cause:**
- User didn't complete authorization in browser
- Browser window closed before completion
- Authorization page didn't load

**Solution:**
- Restart the OAuth flow
- Check internet connection
- Try a different browser if possible

```swift
// Restart OAuth flow
let model = try await AnthropicLanguageModel.withOAuth(
    model: "claude-sonnet-4-5-20250929"
)
// You have 5 minutes to complete authorization in browser
```

---

## Security Considerations

### Token Storage Security

**Keychain Encryption:**
- Tokens are stored in the macOS/iOS keychain
- Keychain is encrypted by the operating system
- Tokens are only accessible to your application
- Biometric protection available (Face ID/Touch ID)

**Best Practices:**
```swift
// ✅ Good: Use keychain for token storage
let model = try await AnthropicLanguageModel.withOAuth(
    model: "claude-sonnet-4-5-20250929"
)

// ❌ Bad: Never store tokens in plaintext
// UserDefaults.standard.set(token, forKey: "api_token")  // DON'T DO THIS

// ❌ Bad: Never hardcode tokens in source
// let token = "sk-ant-api03-..."  // DON'T DO THIS
```

### PKCE (Proof Key for Code Exchange)

Both Anthropic and OpenAI OAuth flows use PKCE for enhanced security:

**What PKCE Prevents:**
- Authorization code interception attacks
- Man-in-the-middle attacks
- Token replay attacks

**How PKCE Works:**
1. Client generates random `code_verifier` (43-128 characters)
2. Client creates `code_challenge` = SHA256(code_verifier)
3. Client sends `code_challenge` during authorization
4. Provider returns authorization code
5. Client sends `code_verifier` during token exchange
6. Provider verifies SHA256(code_verifier) matches original challenge

**Implementation:**
```swift
// PKCE is automatically handled by AnyLanguageModel
// You don't need to implement PKCE manually

// But if you're curious, this is how it works:
let verifier = PKCEHelper.generateCodeVerifier()  // Random string
let challenge = PKCEHelper.generateCodeChallenge(from: verifier)  // SHA256 hash

// Authorization request includes challenge
// Token exchange request includes verifier
```

### State Parameter for CSRF Protection

The OAuth flow uses a `state` parameter to prevent Cross-Site Request Forgery (CSRF) attacks:

**How State Protection Works:**
1. Client generates random `state` parameter
2. Client stores `state` in memory
3. Client includes `state` in authorization URL
4. Provider includes `state` in callback URL
5. Client verifies returned `state` matches original

**State Validation:**
```swift
// State validation is automatic in AnyLanguageModel
// If state doesn't match, you'll get an error:
// "Authentication failed: State parameter mismatch"

// This protects against:
// - CSRF attacks
// - Authorization code injection
// - Session fixation attacks
```

### Token Scopes and Permissions

Request only the minimum scopes needed for your application:

**Anthropic Scopes:**
- `org:create_api_key` - Create API keys (required for inference)
- `user:profile` - Access profile information
- `user:inference` - Use Claude models

**OpenAI Scopes:**
- `openid` - Authentication identifier (required)
- `email` - Access email address
- `profile` - Access profile information
- `offline_access` - Refresh token support

**Principle of Least Privilege:**
```swift
// AnyLanguageModel requests minimum scopes needed
// Don't request additional scopes unless required

// If building a custom OAuth flow, request only what you need
let config = ProviderOAuthConfig(
    clientId: "your-client-id",
    authURL: "https://provider.com/oauth/authorize",
    tokenURL: "https://provider.com/oauth/token",
    scopes: ["minimum", "scopes", "only"],  // Only what you need
    requiresPKCE: true,
    callbackURL: "http://localhost:PORT/callback",
    callbackScheme: "http"
)
```

### Network Security

**HTTPS for Authorization:**
- All OAuth authorization requests use HTTPS
- Token exchange uses HTTPS
- Prevents credential interception

**Local Server Security:**
- Callback server runs on `localhost` only
- Not accessible from external networks
- Automatically shuts down after receiving callback
- 5-minute timeout for safety

**Firewall Considerations:**
```swift
// Local OAuth server needs to accept connections on:
// - Anthropic: localhost:52819
// - OpenAI: localhost:1455

// These are loopback addresses (127.0.0.1) and are:
// - Not accessible from network
// - Blocked by default from external access
// - Safe for OAuth callbacks
```

### Token Transmission

**Secure Token Handling:**
```swift
// ✅ Tokens are always sent with HTTPS
// ✅ Tokens are in Authorization header (not URL)
// ✅ Tokens are never logged by AnyLanguageModel

// Example API request structure:
// POST https://api.anthropic.com/v1/messages
// Authorization: Bearer {access_token}
// Content-Type: application/json
```

### Session Security

**Browser Session:**
- OAuth uses `ASWebAuthenticationSession`
- Ephemeral sessions optional (no cookies saved)
- Secure context for user authorization

**Timeout Protection:**
- OAuth flow has 5-minute timeout
- Server automatically shuts down after callback
- Prevents abandoned OAuth sessions

---

## FAQ

### General Questions

**Q: Do I need to implement OAuth myself?**

A: No! AnyLanguageModel handles all OAuth complexity for you. Just call `.withOAuth()` and the rest is automatic.

```swift
// That's it - OAuth is handled automatically
let model = try await AnthropicLanguageModel.withOAuth(
    model: "claude-sonnet-4-5-20250929"
)
```

**Q: Can I use both OAuth and API keys?**

A: Yes! Both authentication methods work:

```swift
// OAuth (recommended)
let model1 = try await AnthropicLanguageModel.withOAuth(
    model: "claude-sonnet-4-5-20250929"
)

// API Key (traditional)
let model2 = AnthropicLanguageModel(
    apiKey: "sk-ant-api03-...",
    model: "claude-sonnet-4-5-20250929"
)
```

**Q: Which approach should I use?**

A: OAuth is recommended for:
- Development machines
- Applications with user interaction
- Better security posture
- Easier credential management

API keys are better for:
- CI/CD pipelines
- Server environments
- Automated scripts
- Docker containers

**Q: Does OAuth work on iOS?**

A: Yes! OAuth works on both macOS and iOS. The `ASWebAuthenticationSession` API is available on:
- iOS 17.0+
- macOS 14.0+
- visionOS 1.0+

**Q: How long do tokens last?**

A: Token lifetime varies by provider:
- Anthropic: Check `expiresIn` field (typically hours to days)
- OpenAI: Includes refresh tokens for extended access

When a token expires, simply call `.withOAuth()` again to re-authenticate.

**Q: Can I share tokens between apps?**

A: Yes, using keychain access groups:

```swift
let provider = KeychainTokenProvider(
    provider: .anthropic,
    accessGroup: "$(AppIdentifierPrefix)com.yourcompany.shared"
)

// Both apps can access the same token if they:
// 1. Use the same access group
// 2. Have the same App ID prefix
// 3. Include access group in entitlements
```

### Anthropic-Specific Questions

**Q: Which organizations can I access?**

A: The OAuth flow allows you to select an organization during authorization. The token is scoped to that organization.

```swift
// Access organization info from tokens
let tokens = try await oauthHandler.authenticate(provider: "anthropic")
print("Organization: \(tokens.organization?.name ?? "Unknown")")
print("Organization ID: \(tokens.organization?.uuid ?? "Unknown")")
```

**Q: Can I switch organizations?**

A: Yes, delete the cached token and re-authenticate:

```swift
let provider = KeychainTokenProvider(provider: .anthropic)
try await provider.delete()

// Next OAuth call will prompt for organization selection
let model = try await AnthropicLanguageModel.withOAuth(
    model: "claude-sonnet-4-5-20250929"
)
```

**Q: What's the difference between OAuth tokens and API keys?**

A:
- **OAuth tokens**: Generated per-user, organization-scoped, automatic management
- **API keys**: Created in console, manual management, organization-specific

Both work with Claude models, but OAuth provides better security and UX.

### OpenAI-Specific Questions

**Q: Does OpenAI OAuth support refresh tokens?**

A: Yes! OpenAI OAuth includes refresh tokens via the `offline_access` scope. AnyLanguageModel automatically handles token refresh when the access token expires.

**Q: Can I use OAuth with OpenAI API keys?**

A: OAuth is separate from API keys. If you're using OAuth, you don't need an API key. Choose one authentication method:

```swift
// Option 1: OAuth
let model = try await OpenAILanguageModel.withOAuth(model: "gpt-4o-mini")

// Option 2: API Key
let model = OpenAILanguageModel(apiKey: "sk-...", model: "gpt-4o-mini")
```

**Q: Does OAuth work with OpenAI organizations?**

A: Yes, OAuth tokens are associated with your OpenAI account and organization memberships.

### Technical Questions

**Q: Why do I need a local server for OAuth?**

A: OAuth requires a callback URL where the provider sends the authorization code. The local server captures this callback securely on your machine.

**Q: Can I customize the OAuth ports?**

A: The ports are configured for the registered OAuth applications:
- Anthropic: `52819` (cannot be changed)
- OpenAI: `1455` (cannot be changed)

These ports are registered with the providers and must match the callback URLs.

**Q: What happens if my app crashes during OAuth?**

A: The local server will time out after 5 minutes and shut down. You can safely restart the OAuth flow.

**Q: Is OAuth slower than API keys?**

A:
- **First time**: OAuth requires browser interaction (1-2 minutes)
- **Subsequent calls**: OAuth is just as fast as API keys (token cached in keychain)

**Q: Can I use OAuth in command-line tools?**

A: Yes! OAuth works in command-line Swift tools:

```swift
// main.swift
import AnyLanguageModel

@main
struct MyCLI {
    static func main() async throws {
        let model = try await AnthropicLanguageModel.withOAuth(
            model: "claude-sonnet-4-5-20250929"
        )

        let session = LanguageModelSession(model: model)
        let response = try await session.respond {
            Prompt("Hello, Claude!")
        }

        print(response.content)
    }
}
```

**Q: Does OAuth work in CI/CD pipelines?**

A: No, OAuth requires browser interaction and is not suitable for automated environments. Use API keys for CI/CD:

```swift
// CI/CD environments - use API keys
let model = AnthropicLanguageModel(
    apiKey: ProcessInfo.processInfo.environment["ANTHROPIC_API_KEY"]!,
    model: "claude-sonnet-4-5-20250929"
)
```

**Q: How do I debug OAuth issues?**

A: Enable logging to see detailed OAuth flow information:

```swift
// Create OAuth handler with custom logger
let logger = Logger(category: "OAuth")
logger.logLevel = .debug  // Enable debug logging

let handler = OAuthHandler(logger: logger)
let tokens = try await handler.authenticate(provider: "anthropic")

// Check logs for detailed OAuth flow information
```

**Q: Can I manually handle OAuth tokens?**

A: Yes, for advanced use cases:

```swift
import AnyLanguageModel

@MainActor
func manualOAuthFlow() async throws {
    // 1. Perform OAuth flow
    let handler = OAuthHandler()
    let tokens = try await handler.authenticate(provider: "anthropic")

    // 2. Access token details
    print("Access token: \(tokens.accessToken)")
    print("Expires in: \(tokens.expiresIn ?? 0) seconds")
    print("Token type: \(tokens.tokenType ?? "Bearer")")

    // 3. Manually store token (optional)
    let provider = KeychainTokenProvider(provider: .anthropic)
    try await provider.store(token: tokens.accessToken)

    // 4. Use token directly with model
    let model = AnthropicLanguageModel(
        apiKey: tokens.accessToken,
        model: "claude-sonnet-4-5-20250929"
    )
}
```

**Q: Are there rate limits for OAuth?**

A: OAuth authorization requests may be rate-limited by providers. If you encounter rate limits:
- Wait a few minutes before retrying
- Don't repeatedly trigger OAuth flows
- Cache tokens properly to avoid frequent re-authentication

**Q: Can I revoke OAuth tokens programmatically?**

A: Token removal is local (from keychain). To revoke tokens on the provider's side, use their web console:

- **Anthropic**: https://console.anthropic.com/settings/keys
- **OpenAI**: https://platform.openai.com/settings/organization/tokens

**Q: Is my OAuth token synced across devices?**

A: No, tokens are stored in the local keychain and not synced via iCloud. Each device requires separate OAuth authorization.

To enable sync (advanced):
```swift
// Configure iCloud Keychain sync (optional)
let provider = KeychainTokenProvider(
    provider: .anthropic,
    accessGroup: "$(AppIdentifierPrefix)com.yourcompany.yourapp"
)
// Add iCloud Keychain entitlement to your app
```

---

## Summary

OAuth authentication in AnyLanguageModel provides a secure, user-friendly way to authenticate with Anthropic and OpenAI:

**Key Benefits:**
- No API keys in code
- Secure keychain storage
- Automatic token management
- Browser-based authorization
- Organization support (Anthropic)
- Refresh tokens (OpenAI)

**Getting Started:**
```swift
// Just call .withOAuth() - that's it!
let model = try await AnthropicLanguageModel.withOAuth(
    model: "claude-sonnet-4-5-20250929"
)
```

**For More Information:**
- [AnyLanguageModel GitHub](https://github.com/mattt/AnyLanguageModel)
- [Anthropic Console](https://console.anthropic.com)
- [OpenAI Platform](https://platform.openai.com)

Happy coding with secure OAuth authentication!
