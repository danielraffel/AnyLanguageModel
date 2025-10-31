# OAuth Integration Findings & Recommendations

**Date:** 2025-10-30
**Status:** Critical Issues Identified
**Branch:** `feature/oauth-integration`

## Executive Summary

After implementing OAuth authentication for AnyLanguageModel and testing with both Anthropic and OpenAI providers, we've identified several critical issues that prevent the OAuth integration from working as intended.

## Current Status

### ✅ What Works
- OAuth flow completes successfully for both providers
- Browser authorization works correctly
- Tokens are stored securely in macOS keychain
- LocalOAuthServer handles callbacks properly
- Token caching and retrieval works

### ❌ What Doesn't Work
1. **Anthropic OAuth tokens are restricted** - Cannot be used for general API access
2. **API calls fail with URLSessionError.invalidResponse** - Tokens rejected by API
3. **ASWebAuthenticationSession crashes** - When `.cancel()` is called during OAuth flow
4. **Missing state parameter** - Anthropic requires state in token exchange (non-standard)

## Critical Issue: OAuth Token Restrictions

### The Problem

**Anthropic's Claude Code OAuth tokens are restricted and cannot be used for general API access.**

When attempting to use OAuth tokens obtained through the Claude Code OAuth flow with the Anthropic API, the following error is returned:

```
"This credential is only authorized for use with Claude Code and cannot be used for other API requests."
```

### Evidence

1. **GitHub Issue #8060**: Multiple users reporting this restriction
2. **opencode Issue #417**: Questions about how to bypass this limitation
3. **Web Search Results**: Confirmed that tokens are intentionally restricted
4. **Our Testing**: URLSessionError.invalidResponse when making API calls with OAuth tokens

### Why This Happens

The OAuth client IDs we're using (`9d1c250a-e61b-44d9-88ed-5944d1962f5e` for Anthropic) are registered specifically for Claude Code CLI usage. Anthropic restricts these tokens to prevent third-party applications from using them.

### Impact

**The entire OAuth integration for Anthropic is non-functional for general API access.** Users can complete the OAuth flow and receive tokens, but those tokens cannot be used to make API calls.

## Comparison: ClaudeTheArtist OAuth Implementation

### Key Findings from ClaudeTheArtist

After analyzing the ClaudeTheArtist codebase at `/Users/danielraffel/Code/ClaudeTheArtist`, I found:

1. **Hybrid Strategy**: Uses app-native OAuth first, falls back to proxy-based auth
2. **Python Wrapper**: API calls are made via Python wrapper, not directly from Swift
3. **Token Refresh**: Full refresh token implementation with automatic renewal
4. **State Parameter**: Includes state parameter in Anthropic token exchange (critical!)
5. **Retry Logic**: 3x exponential backoff for network resilience

### Critical Difference: State Parameter

**ClaudeTheArtist includes the state parameter in Anthropic's token exchange:**

```swift
// ClaudeTheArtist approach
if config.tokenURL.contains("anthropic.com"), let stateValue = state {
    tokenParams["state"] = stateValue
}
```

**AnyLanguageModel is missing this!** This may be why tokens aren't working correctly.

## Authentication Options for Swift

### Option 1: Standard API Keys (Current Working Approach)
**Status:** ✅ Works
**Method:** Use `ANTHROPIC_API_KEY` environment variable

```swift
let model = AnthropicLanguageModel(
    apiKey: ProcessInfo.processInfo.environment["ANTHROPIC_API_KEY"]!,
    model: "claude-sonnet-4-5-20250929"
)
```

**Pros:**
- Works reliably
- Simple to implement
- No restrictions

**Cons:**
- Requires manual API key management
- Users must visit console.anthropic.com
- API keys need to be stored securely

### Option 2: Claude Agent SDK (TypeScript/Python Only)
**Status:** ❌ Not available for Swift
**Available in:** TypeScript, Python

The Claude Agent SDK provides agent capabilities but is not available in Swift. No official Swift bindings exist.

### Option 3: Custom OAuth with Registered Client ID
**Status:** ⚠️ Requires Anthropic approval
**Complexity:** High

To make OAuth work, we would need to:

1. **Register our own OAuth client** with Anthropic
   - Apply through Anthropic's developer program
   - Get a client ID that's authorized for API access (not restricted to Claude Code)
   - May require business justification or partnership agreement

2. **Update ProviderOAuthConfig** with our own client ID
   ```swift
   public static let anthropic = ProviderOAuthConfig(
       clientId: "OUR-REGISTERED-CLIENT-ID", // Not Claude Code's ID
       authURL: "https://claude.ai/oauth/authorize",
       tokenURL: "https://console.anthropic.com/v1/oauth/token",
       // ...
   )
   ```

3. **Fix missing state parameter** in token exchange
4. **Implement token refresh** for long-term viability

**Pros:**
- OAuth user experience
- No manual API key management
- Automatic token refresh

**Cons:**
- Requires Anthropic approval (may take weeks/months)
- May not be granted for all use cases
- Additional complexity vs API keys

### Option 4: Proxy-Based OAuth (ClaudeTheArtist Approach)
**Status:** ⚠️ Requires proxy server infrastructure
**Complexity:** High

ClaudeTheArtist uses a hybrid approach with a proxy server for OAuth:

**Architecture:**
```
Swift App → Proxy Server → Anthropic OAuth → Anthropic API
```

**Requirements:**
- Deploy and maintain OAuth proxy server
- Handle token exchange server-side
- Proxy API requests through server
- Manage rate limiting and costs

**Pros:**
- Full control over OAuth flow
- Can handle multiple providers
- Centralized token management

**Cons:**
- Infrastructure costs
- Operational complexity
- Privacy concerns (tokens pass through proxy)
- Not suitable for open-source library

## Immediate Fixes Required

### 1. Add State Parameter to Token Exchange (Critical)
**File:** `Sources/AnyLanguageModel/Auth/OAuthHandler.swift`
**Line:** ~237
**Time Estimate:** 5 minutes

```swift
// Add state parameter for Anthropic (required by their API)
if config.tokenURL.contains("anthropic.com"), let stateValue = state {
    tokenParams["state"] = stateValue
}
```

**Why:** Anthropic's API requires the state parameter in token exchange (non-standard OAuth behavior). Without it, token exchange may fail.

### 2. Fix ASWebAuthenticationSession Crash
**File:** `Sources/AnyLanguageModel/Auth/OAuthHandler.swift`
**Lines:** 95-100
**Time Estimate:** 10 minutes

**Problem:** Calling `authSession?.cancel()` from within the LocalOAuthServer callback triggers the ASWebAuthenticationSession completion handler, which tries to access main-actor properties from a background thread.

**Solution:** Don't call `.cancel()` directly. Instead, set a flag and let the session complete naturally:

```swift
// BEFORE (causes crash)
await MainActor.run {
    self.logger.info("OAuth successful - dismissing browser")
    self.isOAuthCompleted = true
    self.authSession?.cancel()  // ❌ This causes crash
    self.authSession = nil
}

// AFTER (safe)
await MainActor.run {
    self.logger.info("OAuth successful - dismissing browser")
    self.isOAuthCompleted = true
    // Don't call cancel - let session complete naturally
    self.authSession = nil
}
```

### 3. Implement Token Refresh
**File:** `Sources/AnyLanguageModel/Auth/KeychainStore.swift` + new `OAuthTokenManager.swift`
**Time Estimate:** 20 minutes

Add token refresh capability so tokens don't expire during long-running sessions.

### 4. Add Retry Logic
**File:** `Sources/AnyLanguageModel/Auth/OAuthHandler.swift`
**Line:** ~249 (in exchangeCodeForTokens)
**Time Estimate:** 15 minutes

Already partially implemented, but needs testing and verification.

## Recommendations

### Short Term (Next Steps)

1. **Apply the three immediate fixes** (state parameter, crash fix, token refresh)
2. **Document the OAuth restriction** clearly in README and OAUTH_GUIDE
3. **Add error messaging** to inform users why OAuth tokens don't work for API calls
4. **Keep API key authentication** as the primary method

### Medium Term (1-2 months)

1. **Research registering our own OAuth client** with Anthropic
   - Contact Anthropic developer relations
   - Explain the use case (open-source Swift library)
   - Request non-restricted client ID for API access

2. **Implement full token refresh** with background renewal
3. **Add comprehensive error handling** with user-friendly messages

### Long Term (3-6 months)

1. **Evaluate proxy-based OAuth** if direct OAuth not approved
2. **Consider Claude Agent SDK integration** when Swift support becomes available
3. **Explore alternative authentication methods** (e.g., machine-to-machine tokens)

## OpenAI OAuth Status

### Current Status: Unclear

We haven't tested OpenAI OAuth thoroughly enough to know if their tokens work for API access. OpenAI's OAuth implementation may have different restrictions.

**Next Steps:**
1. Test OpenAI OAuth tokens with actual API calls
2. Verify if authorization header format is correct
3. Check if OpenAI has similar restrictions to Anthropic

## User Impact

### What Users Experience Now

1. **OAuth flow completes** - Browser opens, user authorizes, success page shown
2. **Tokens are cached** - Second run doesn't require browser
3. **API calls fail** - URLSessionError.invalidResponse
4. **Confusing UX** - OAuth appears to work but doesn't

### What Users Should Use Instead

**For now, users should use standard API keys:**

```swift
// ✅ This works
let model = AnthropicLanguageModel(
    apiKey: ProcessInfo.processInfo.environment["ANTHROPIC_API_KEY"]!,
    model: "claude-sonnet-4-5-20250929"
)

// ❌ This doesn't work yet
let model = try await AnthropicLanguageModel.withOAuth(
    model: "claude-sonnet-4-5-20250929"
)
```

## Documentation Updates Needed

### README.md

Update the OAuth section to clearly state:

> **⚠️ Note:** OAuth authentication for Anthropic is currently non-functional due to token restrictions. OAuth tokens obtained through Claude Code's OAuth flow cannot be used for general API access. Please use API keys instead.
>
> We're working with Anthropic to obtain OAuth client credentials that work for API access. Until then, please use the API key method shown below.

### OAUTH_GUIDE.md

Add a prominent section at the top:

> ## ⚠️ Important: OAuth Limitations
>
> **Current Status:** Anthropic OAuth tokens are restricted to Claude Code CLI only.
>
> This guide documents the OAuth implementation, but please note that OAuth authentication currently does not work for making API calls to Anthropic's API. The OAuth flow completes successfully and tokens are stored, but those tokens cannot be used for API requests.
>
> **Recommended:** Use API key authentication instead (see below).

### TESTING.md

Add test case for token restriction error:

```markdown
#### Test: OAuth Token Restriction

**Expected behavior:**
- OAuth flow completes successfully
- Tokens stored in keychain
- API call fails with clear error message about token restrictions
- Error message guides user to use API keys instead
```

## Technical Details

### Current OAuth Client IDs

**Anthropic:**
- Client ID: `9d1c250a-e61b-44d9-88ed-5944d1962f5e`
- Registered for: Claude Code CLI
- Restriction: "only authorized for use with Claude Code"

**OpenAI:**
- Client ID: `app_EMoamEEZ73f0CkXaXp7hrann`
- Registered for: Unknown (need to verify)
- Restriction: Unknown (need to test)

### Token Storage

Tokens are stored in macOS Keychain with the following keys:
- `com.anylanguagemodel.anthropic` (Anthropic tokens)
- `com.anylanguagemodel.openai` (OpenAI tokens)

Access: `kSecAttrAccessibleAfterFirstUnlock` (available after device unlock)

### Token Format

```swift
public struct OAuthTokens: Codable, Sendable {
    public let accessToken: String
    public let refreshToken: String?
    public let expiresIn: Int?
    public let receivedAt: Date
}
```

## Related Files

### Analysis Documents (in proposals/ai-gateway-integration/)
- `OAUTH_ANALYSIS.md` - Architectural comparison with ClaudeTheArtist
- `OAUTH_DIFFERENCES.md` - Side-by-side code comparisons
- `OAUTH_FIX_CHECKLIST.md` - Step-by-step fix instructions
- `OAUTH_README.md` - Quick-start guide to OAuth docs

### Implementation Files
- `Sources/AnyLanguageModel/Auth/OAuthHandler.swift` - OAuth flow coordinator
- `Sources/AnyLanguageModel/Auth/ProviderOAuthConfig.swift` - Provider configurations
- `Sources/AnyLanguageModel/Auth/KeychainStore.swift` - Token storage
- `Sources/AnyLanguageModel/Auth/LocalOAuthServer.swift` - Callback server
- `Sources/AnyLanguageModel/Models/AnthropicLanguageModel+OAuth.swift` - OAuth methods
- `Sources/AnyLanguageModel/Models/OpenAILanguageModel+OAuth.swift` - OAuth methods

## Questions for Anthropic

If we reach out to Anthropic about OAuth access, here are the key questions:

1. **Can we register an OAuth client for open-source library usage?**
   - Use case: Swift library for macOS/iOS developers
   - Target audience: Developers building Anthropic-powered applications
   - Distribution: Open-source on GitHub

2. **What are the requirements for OAuth client registration?**
   - Application process
   - Approval criteria
   - Timeline for approval

3. **Are there alternative authentication methods for native apps?**
   - Machine-to-machine tokens
   - App-specific credentials
   - Delegated access patterns

4. **Why is the state parameter required in token exchange?**
   - This is non-standard OAuth 2.0 behavior
   - Documentation doesn't mention this requirement
   - Can this be clarified in API docs?

## Conclusion

The OAuth integration is **technically complete but functionally broken** due to Anthropic's token restrictions. The code works correctly for the OAuth flow itself, but the tokens obtained cannot be used for their intended purpose (making API calls).

**Immediate Action Required:**
1. Apply the three immediate fixes
2. Update documentation to reflect OAuth limitations
3. Guide users to use API keys instead
4. Contact Anthropic about OAuth client registration

**Long-term Goal:**
Obtain proper OAuth client credentials from Anthropic that aren't restricted to Claude Code, enabling a seamless OAuth experience for AnyLanguageModel users.

---

**Last Updated:** 2025-10-30
**Next Review:** After hearing back from Anthropic about OAuth client registration
