# OAuth Integration Testing Guide

This guide provides step-by-step instructions for testing and validating the OAuth integration in AnyLanguageModel.

## Quick Start: Automated Validation

The fastest way to validate OAuth is to use the provided validation tool:

```bash
cd Examples/OAuthValidation
swift run
```

This will:
1. Check if OAuth tokens exist in keychain
2. Trigger OAuth flow if needed (opens browser)
3. Make test API calls to both Anthropic and OpenAI
4. Report success/failure for each provider

## Manual Testing Steps

### Prerequisites

- macOS 14.0+ or iOS 17.0+
- Xcode with Swift 6.1+
- Internet connection
- Web browser for OAuth authorization

### Phase 1: Anthropic OAuth Authentication

#### Test 1.1: First-Time Authentication

**What to test:** Initial OAuth flow for Anthropic

**Steps:**
1. Ensure no existing OAuth tokens:
   ```swift
   let keychain = KeychainStore()
   try await keychain.delete(for: .anthropic)
   ```

2. Create a simple test script:
   ```swift
   import AnyLanguageModel

   @main
   struct AnthropicOAuthTest {
       static func main() async throws {
           print("🔐 Testing Anthropic OAuth authentication...")

           // This should trigger OAuth flow (opens browser)
           let model = try await AnthropicLanguageModel.withOAuth(
               model: "claude-sonnet-4-5-20250929"
           )

           print("✅ Model created successfully")

           // Make a test API call
           let session = LanguageModelSession(model: model)
           let response = try await session.respond {
               Prompt("Say 'OAuth authentication successful!'")
           }

           print("✅ API call successful: \(response.content)")
       }
   }
   ```

3. Run the test:
   ```bash
   swift run
   ```

**Expected behavior:**
- ✅ Safari/browser opens to `https://claude.ai/oauth/authorize`
- ✅ User sees Claude authorization page
- ✅ After authorizing, browser shows success page
- ✅ Browser redirects to `http://localhost:52819/callback`
- ✅ Terminal shows "Model created successfully"
- ✅ API call completes and returns expected response

**Success criteria:**
- OAuth flow completes without errors
- Token is stored in keychain
- API call succeeds with OAuth access token

#### Test 1.2: Subsequent Authentication (Cached Token)

**What to test:** Token retrieval from keychain

**Steps:**
1. Run the same test again without clearing keychain
2. Observe that browser does NOT open

**Expected behavior:**
- ✅ No browser window opens
- ✅ Model created instantly from cached token
- ✅ API call succeeds immediately

**Success criteria:**
- OAuth flow is skipped (browser doesn't open)
- Token retrieved from keychain successfully
- API call works with cached token

#### Test 1.3: Connection Status Check

**What to test:** Checking if OAuth is connected

**Steps:**
```swift
let isConnected = await AnthropicLanguageModel.isOAuthConnected()
print("Anthropic connected: \(isConnected)")
```

**Expected behavior:**
- ✅ Returns `true` if tokens exist in keychain
- ✅ Returns `false` if no tokens

#### Test 1.4: Disconnect OAuth

**What to test:** Removing OAuth tokens

**Steps:**
```swift
try await AnthropicLanguageModel.disconnectOAuth()
print("✅ Disconnected from Anthropic")
```

**Expected behavior:**
- ✅ Tokens removed from keychain
- ✅ No errors thrown
- ✅ Next `withOAuth()` call triggers OAuth flow again

#### Test 1.5: Force Re-authentication

**What to test:** Forcing new OAuth flow even with valid token

**Steps:**
```swift
let model = try await AnthropicLanguageModel.withOAuth(
    model: "claude-sonnet-4-5-20250929",
    forceReauth: true
)
```

**Expected behavior:**
- ✅ Browser opens even if valid token exists
- ✅ User re-authorizes
- ✅ New token replaces old token in keychain

### Phase 2: OpenAI OAuth Authentication

#### Test 2.1: First-Time Authentication

**What to test:** Initial OAuth flow for OpenAI

**Steps:**
1. Clear existing tokens:
   ```swift
   let keychain = KeychainStore()
   try await keychain.delete(for: .openai)
   ```

2. Create test script:
   ```swift
   import AnyLanguageModel

   @main
   struct OpenAIOAuthTest {
       static func main() async throws {
           print("🔐 Testing OpenAI OAuth authentication...")

           let model = try await OpenAILanguageModel.withOAuth(
               model: "gpt-4o-mini"
           )

           print("✅ Model created successfully")

           let session = LanguageModelSession(model: model)
           let response = try await session.respond {
               Prompt("Say 'OAuth authentication successful!'")
           }

           print("✅ API call successful: \(response.content)")
       }
   }
   ```

3. Run the test

**Expected behavior:**
- ✅ Browser opens to `https://auth.openai.com/oauth/authorize`
- ✅ User sees OpenAI authorization page
- ✅ After authorizing, browser shows success page
- ✅ Browser redirects to `http://localhost:1455/auth/callback`
- ✅ API call succeeds

**Success criteria:**
- OAuth flow completes without errors
- Token stored in keychain
- API call works with OAuth token

#### Test 2.2: Subsequent Authentication (Cached Token)

Same as Test 1.2 but for OpenAI.

#### Test 2.3: Connection Status Check

```swift
let isConnected = await OpenAILanguageModel.isOAuthConnected()
print("OpenAI connected: \(isConnected)")
```

#### Test 2.4: Disconnect OAuth

```swift
try await OpenAILanguageModel.disconnectOAuth()
```

#### Test 2.5: Force Re-authentication

```swift
let model = try await OpenAILanguageModel.withOAuth(
    model: "gpt-4o-mini",
    forceReauth: true
)
```

### Phase 3: Advanced Features Testing

#### Test 3.1: Streaming with OAuth

**What to test:** Streaming responses work with OAuth tokens

**Steps:**
```swift
let model = try await AnthropicLanguageModel.withOAuth(
    model: "claude-sonnet-4-5-20250929"
)

let session = LanguageModelSession(model: model)

for try await chunk in session.stream {
    Prompt("Count from 1 to 10")
} {
    print(chunk.content, terminator: "")
}
```

**Expected behavior:**
- ✅ Streaming works normally
- ✅ Tokens are streamed in real-time

#### Test 3.2: Tool Calling with OAuth

**What to test:** Tool invocation works with OAuth

**Steps:**
```swift
struct WeatherTool: Tool {
    let name = "getWeather"
    let description = "Get weather for a city"

    @Generable
    struct Arguments {
        var city: String
    }

    func call(arguments: Arguments) async throws -> String {
        "The weather in \(arguments.city) is sunny"
    }
}

let model = try await AnthropicLanguageModel.withOAuth(
    model: "claude-sonnet-4-5-20250929"
)

let session = LanguageModelSession(model: model, tools: [WeatherTool()])
let response = try await session.respond {
    Prompt("What's the weather in Paris?")
}
```

**Expected behavior:**
- ✅ Tool is invoked correctly
- ✅ Response includes tool results

#### Test 3.3: Multiple Providers Simultaneously

**What to test:** Both providers can be used at the same time

**Steps:**
```swift
let anthropic = try await AnthropicLanguageModel.withOAuth(
    model: "claude-sonnet-4-5-20250929"
)

let openai = try await OpenAILanguageModel.withOAuth(
    model: "gpt-4o-mini"
)

// Use both models...
```

**Expected behavior:**
- ✅ Both models work independently
- ✅ Tokens are isolated in keychain
- ✅ No conflicts between providers

#### Test 3.4: Token Expiry Handling

**What to test:** Expired tokens trigger re-authentication

**Note:** This is difficult to test without waiting for token expiry. You can manually test by:

1. Clearing the token
2. Running again (should trigger OAuth)

Or simulate expiry by modifying the token's `receivedAt` time in keychain.

### Phase 4: Error Handling Testing

#### Test 4.1: User Cancels OAuth

**Steps:**
1. Trigger OAuth flow
2. Close browser without authorizing

**Expected behavior:**
- ✅ Error thrown: `OAuthError.cancelled`
- ✅ App handles error gracefully
- ✅ Can retry authentication

#### Test 4.2: Network Error During Token Exchange

**Steps:**
1. Disconnect from internet
2. Trigger OAuth flow
3. Authorize in browser

**Expected behavior:**
- ✅ Error thrown: `OAuthError.networkError`
- ✅ Clear error message displayed
- ✅ App can recover when network restored

#### Test 4.3: Port Already in Use

**Steps:**
1. Start OAuth server manually on port 52819
2. Try to authenticate with Anthropic

**Expected behavior:**
- ✅ Error thrown indicating port unavailable
- ✅ Suggestion to wait and try again
- ✅ Can retry after port is released

### Phase 5: Backward Compatibility Testing

#### Test 5.1: API Key Authentication Still Works

**What to test:** Existing API key approach unchanged

**Steps:**
```swift
// Old approach should still work
let model = AnthropicLanguageModel(
    apiKey: ProcessInfo.processInfo.environment["ANTHROPIC_API_KEY"]!,
    model: "claude-sonnet-4-5-20250929"
)

let session = LanguageModelSession(model: model)
let response = try await session.respond {
    Prompt("Hello!")
}
```

**Expected behavior:**
- ✅ Model works with API key
- ✅ No OAuth flow triggered
- ✅ All features work normally

**Success criteria:**
- Existing code continues to work
- No breaking changes
- API key and OAuth can coexist

## Validation Checklist

Use this checklist to ensure complete testing:

### Anthropic (Claude)
- [ ] First-time OAuth flow completes successfully
- [ ] Token cached and reused on subsequent calls
- [ ] `isOAuthConnected()` returns correct status
- [ ] `disconnectOAuth()` removes token
- [ ] `forceReauth` triggers new OAuth flow
- [ ] API calls work with OAuth token
- [ ] Streaming works
- [ ] Tool calling works
- [ ] User cancellation handled gracefully
- [ ] Network errors handled

### OpenAI (GPT)
- [ ] First-time OAuth flow completes successfully
- [ ] Token cached and reused on subsequent calls
- [ ] `isOAuthConnected()` returns correct status
- [ ] `disconnectOAuth()` removes token
- [ ] `forceReauth` triggers new OAuth flow
- [ ] API calls work with OAuth token
- [ ] Streaming works
- [ ] Tool calling works
- [ ] User cancellation handled gracefully
- [ ] Network errors handled

### General
- [ ] Both providers work simultaneously
- [ ] Tokens are isolated per provider
- [ ] Existing API key approach still works
- [ ] No breaking changes to existing code
- [ ] Documentation is accurate and helpful
- [ ] Example app runs successfully

## Platform-Specific Testing

### macOS
```bash
# Run validation on macOS
cd Examples/OAuthValidation
swift run
```

### iOS/visionOS
1. Create an Xcode project
2. Add AnyLanguageModel as a dependency
3. Run on device (OAuth requires real device, not simulator for browser redirect)
4. Test OAuth flow on device

## Performance Testing

### Token Retrieval Speed

**Expected:** < 10ms to retrieve token from keychain

```swift
let start = Date()
let model = try await AnthropicLanguageModel.withOAuth(
    model: "claude-sonnet-4-5-20250929"
)
let duration = Date().timeIntervalSince(start)
print("Token retrieval took: \(duration * 1000)ms")
```

### OAuth Flow Completion Time

**Expected:** 5-30 seconds (depends on user authorization speed)

## Security Testing

### Test OAuth State Parameter

**What to test:** CSRF protection works

The state parameter should be validated automatically. You can verify by:
1. Checking logs for "State mismatch" if tampering attempted
2. Ensuring authorization only completes with matching state

### Test Token Storage Security

**What to test:** Tokens stored securely in keychain

```bash
# Tokens should NOT be visible in:
defaults read com.yourapp  # UserDefaults
cat ~/Library/Preferences/com.yourapp.plist  # Preferences

# Tokens SHOULD be in keychain:
# Use Keychain Access.app to verify tokens exist under:
# com.anylanguagemodel.anthropic
# com.anylanguagemodel.openai
```

## Troubleshooting Common Issues

### Issue: "Port already in use"

**Solution:** Wait 30 seconds for port to be released, or restart app

### Issue: Browser doesn't open

**Solution:** Check app sandbox entitlements, ensure network access allowed

### Issue: "State parameter mismatch"

**Solution:** Possible CSRF attack or timing issue. Clear tokens and retry.

### Issue: Token retrieval fails

**Solution:** Check keychain access entitlements in app

## Reporting Issues

When reporting OAuth integration issues, please include:

1. Platform (macOS/iOS/visionOS)
2. OS version
3. Swift/Xcode version
4. Provider (Anthropic/OpenAI)
5. Error message
6. Console logs
7. Steps to reproduce

## Continuous Integration Testing

For CI/CD environments, OAuth requires interactive browser access which isn't available. Use API keys instead:

```bash
# In CI, use traditional API key approach
export ANTHROPIC_API_KEY=your_key
export OPENAI_API_KEY=your_key

swift test
```

## Success Criteria

OAuth integration is considered validated when:

✅ All tests in validation checklist pass
✅ Both Anthropic and OpenAI OAuth flows complete successfully
✅ Tokens are cached and reused correctly
✅ API calls work with OAuth tokens
✅ Error handling is robust
✅ Existing API key approach continues to work
✅ No breaking changes to existing code
✅ Documentation is comprehensive
✅ Example app demonstrates all features

## Next Steps After Validation

Once validation is complete:

1. Use OAuth in your application by following examples
2. Refer to `OAUTH_GUIDE.md` for detailed usage instructions
3. Check `README.md` for integration examples
4. Run `Examples/OAuthValidation` periodically to verify tokens still work

---

**Note:** This OAuth implementation uses PKCE (Proof Key for Code Exchange) for security and does not require client secrets. The OAuth flow happens entirely on-device with no intermediary servers.
