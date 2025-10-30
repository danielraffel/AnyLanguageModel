# OAuth Validation Tool

A command-line Swift tool for validating OAuth authentication with AI model providers.

## Overview

This tool demonstrates and validates OAuth authentication for:
- **Anthropic** (Claude)
- **OpenAI** (GPT)

It checks for existing authentication, triggers OAuth flows if needed, and validates that the tokens work by making test API calls.

## Features

- ✅ **Automatic Token Detection**: Checks if tokens already exist in the system keychain
- ✅ **OAuth Flow**: Opens browser for authentication if not already connected
- ✅ **Token Validation**: Makes test API calls to confirm credentials work
- ✅ **Clear Status Output**: Shows connection status for each provider
- ✅ **Error Handling**: Provides detailed error messages for troubleshooting
- ✅ **Secure Storage**: All tokens are stored in the macOS keychain

## Requirements

- macOS 14.0 or later
- Swift 6.1 or later
- Xcode 16 or later (for building)

## Usage

### Running the Validation Tool

From the `Examples/OAuthValidation` directory:

```bash
swift run
```

### What Happens

1. **First Run (Not Authenticated)**:
   - The tool checks for existing OAuth tokens in keychain
   - If none found, it opens your browser to authenticate
   - You'll authorize the app on the provider's website
   - Tokens are securely stored in the keychain
   - A test API call validates the token works

2. **Subsequent Runs (Already Authenticated)**:
   - The tool finds existing tokens in keychain
   - Skips the OAuth flow (no browser opens)
   - Makes a test API call to confirm tokens still work
   - Shows authentication status

### Expected Output

```
╔════════════════════════════════════════════════════════════╗
║        AnyLanguageModel OAuth Validation Tool              ║
║                                                            ║
║  This tool validates OAuth authentication for:            ║
║  • Anthropic (Claude)                                      ║
║  • OpenAI (GPT)                                            ║
║                                                            ║
║  If not already authenticated, a browser will open to      ║
║  complete the OAuth flow. Tokens are securely stored       ║
║  in the system keychain for future use.                    ║
╚════════════════════════════════════════════════════════════╝

============================================================
Anthropic OAuth Validation
============================================================
✓ Anthropic OAuth tokens found in keychain
ℹ Testing API call with authenticated model...
✓ API call successful!
ℹ Response: Hello from Claude!

============================================================
OpenAI OAuth Validation
============================================================
✓ OpenAI OAuth tokens found in keychain
ℹ Testing API call with authenticated model...
✓ API call successful!
ℹ Response: Hello from OpenAI!

============================================================
Validation Complete
============================================================

Authentication Status:
  Anthropic: ✓ Connected
  OpenAI:    ✓ Connected

✓ All providers are authenticated and working!
You can now use both providers in your applications.
```

## OAuth Flow Details

### Anthropic OAuth

- **Authorization URL**: `https://claude.ai/oauth/authorize`
- **Token URL**: `https://claude.ai/oauth/token`
- **Callback Port**: 52819
- **Scopes**: `read` (default)
- **PKCE**: Required

### OpenAI OAuth

- **Authorization URL**: `https://auth.openai.com/oauth/authorize`
- **Token URL**: `https://auth.openai.com/oauth/token`
- **Callback Port**: 1455
- **Scopes**: OpenAI default scopes
- **PKCE**: Required

## Disconnecting OAuth

To remove stored tokens and force re-authentication, you can call the disconnect methods in your code:

```swift
// Disconnect Anthropic
try await AnthropicLanguageModel.disconnectOAuth()

// Disconnect OpenAI
try await OpenAILanguageModel.disconnectOAuth()
```

Or manually remove tokens from the macOS Keychain app:
1. Open **Keychain Access**
2. Search for "anthropic" or "openai"
3. Delete the corresponding keychain items

## Using OAuth in Your Application

After validating OAuth works, you can use it in your own applications:

```swift
import AnyLanguageModel

@MainActor
func example() async throws {
    // Anthropic
    let anthropicModel = try await AnthropicLanguageModel.withOAuth(
        model: "claude-sonnet-4-5-20250929"
    )

    let anthropicSession = LanguageModelSession(model: anthropicModel)
    let anthropicResponse = try await anthropicSession.respond {
        Prompt("What's the weather like?")
    }
    print(anthropicResponse.content)

    // OpenAI
    let openaiModel = try await OpenAILanguageModel.withOAuth(
        model: "gpt-4o-mini"
    )

    let openaiSession = LanguageModelSession(model: openaiModel)
    let openaiResponse = try await openaiSession.respond {
        Prompt("Tell me a joke")
    }
    print(openaiResponse.content)
}
```

## Troubleshooting

### Browser Doesn't Open

If the OAuth browser window doesn't open automatically:
- Check that you're running on macOS (not Linux)
- Ensure you have a default browser configured
- Try running with elevated permissions if needed

### Authentication Fails

If authentication fails:
- Check your internet connection
- Ensure the provider's OAuth service is available
- Try disconnecting and re-authenticating
- Check console output for specific error messages

### Token Expired

If you see "token expired" errors:
- The tool will automatically trigger a new OAuth flow
- Just complete the authentication again
- Tokens are refreshed automatically

### Port Already in Use

If you see "port already in use" errors:
- Close any other instances of the validation tool
- Check if another app is using port 52819 (Anthropic) or 1455 (OpenAI)
- Wait a few seconds and try again

## Project Structure

```
Examples/OAuthValidation/
├── Package.swift           # Swift package definition
├── README.md              # This file
└── Sources/
    └── main.swift         # OAuth validation implementation
```

## Dependencies

This example depends on the parent `AnyLanguageModel` package, which includes:
- OAuth handling with PKCE support
- Keychain storage for secure token persistence
- Anthropic and OpenAI API integrations
- Local OAuth callback server

## Learn More

- [AnyLanguageModel Documentation](../../README.md)
- [Anthropic OAuth Documentation](https://docs.anthropic.com/en/api/oauth)
- [OpenAI OAuth Documentation](https://platform.openai.com/docs/guides/oauth)

## License

This example is part of the AnyLanguageModel project. See the main project for license information.
