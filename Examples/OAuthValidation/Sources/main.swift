import AnyLanguageModel
import Foundation

// MARK: - Console Output Helpers

func printSection(_ title: String) {
    print("\n\(String(repeating: "=", count: 60))")
    print(title)
    print(String(repeating: "=", count: 60))
}

func printSuccess(_ message: String) {
    print("✓ \(message)")
}

func printError(_ message: String) {
    print("✗ \(message)")
}

func printInfo(_ message: String) {
    print("ℹ \(message)")
}

// MARK: - Anthropic Validation

@MainActor
func validateAnthropic() async {
    printSection("Anthropic OAuth Validation")

    // Check if already authenticated
    let isConnected = await AnthropicLanguageModel.isOAuthConnected()

    if isConnected {
        printSuccess("Anthropic OAuth tokens found in keychain")
    } else {
        printInfo("No Anthropic OAuth tokens found")
        printInfo("Starting OAuth flow (browser will open)...")
    }

    // Attempt to authenticate or use cached tokens
    do {
        let model = try await AnthropicLanguageModel.withOAuth(
            model: "claude-sonnet-4-5-20250929"
        )

        if !isConnected {
            printSuccess("OAuth authentication successful!")
            printSuccess("Tokens stored in keychain for future use")
        }

        // Make a simple API call to validate the token works
        printInfo("Testing API call with authenticated model...")

        let session = LanguageModelSession(model: model)
        let response = try await session.respond(to: "Say 'Hello from Claude!' and nothing else.")

        printSuccess("API call successful!")
        printInfo("Response: \(response.content)")

    } catch let error as OAuthError {
        printError("Anthropic OAuth failed: \(error.localizedDescription)")
    } catch {
        printError("Anthropic validation failed: \(error.localizedDescription)")
    }
}

// MARK: - OpenAI Validation

@MainActor
func validateOpenAI() async {
    printSection("OpenAI OAuth Validation")

    // Check if already authenticated
    let isConnected = await OpenAILanguageModel.isOAuthConnected()

    if isConnected {
        printSuccess("OpenAI OAuth tokens found in keychain")
    } else {
        printInfo("No OpenAI OAuth tokens found")
        printInfo("Starting OAuth flow (browser will open)...")
    }

    // Attempt to authenticate or use cached tokens
    do {
        let model = try await OpenAILanguageModel.withOAuth(
            model: "gpt-4o-mini"
        )

        if !isConnected {
            printSuccess("OAuth authentication successful!")
            printSuccess("Tokens stored in keychain for future use")
        }

        // Make a simple API call to validate the token works
        printInfo("Testing API call with authenticated model...")

        let session = LanguageModelSession(model: model)
        let response = try await session.respond(to: "Say 'Hello from OpenAI!' and nothing else.")

        printSuccess("API call successful!")
        printInfo("Response: \(response.content)")

    } catch let error as OAuthError {
        printError("OpenAI OAuth failed: \(error.localizedDescription)")
    } catch {
        printError("OpenAI validation failed: \(error.localizedDescription)")
    }
}

// MARK: - Main Entry Point

@MainActor
func main() async {
    print("""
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
    """)

    // Validate Anthropic
    await validateAnthropic()

    // Add a small delay between providers
    try? await Task.sleep(nanoseconds: 1_000_000_000) // 1 second

    // Validate OpenAI
    await validateOpenAI()

    // Summary
    printSection("Validation Complete")

    let anthropicConnected = await AnthropicLanguageModel.isOAuthConnected()
    let openaiConnected = await OpenAILanguageModel.isOAuthConnected()

    print("\nAuthentication Status:")
    print("  Anthropic: \(anthropicConnected ? "✓ Connected" : "✗ Not Connected")")
    print("  OpenAI:    \(openaiConnected ? "✓ Connected" : "✗ Not Connected")")

    if anthropicConnected && openaiConnected {
        print("\n✓ All providers are authenticated and working!")
        print("You can now use both providers in your applications.")
    } else if anthropicConnected || openaiConnected {
        print("\n⚠ Some providers are not authenticated.")
        print("Run this tool again to complete authentication for all providers.")
    } else {
        print("\n✗ No providers are authenticated.")
        print("Please check the errors above and try again.")
    }

    print("\nTo disconnect a provider, use:")
    if anthropicConnected {
        print("  await AnthropicLanguageModel.disconnectOAuth()")
    }
    if openaiConnected {
        print("  await OpenAILanguageModel.disconnectOAuth()")
    }
}

// Run the async main function
await main()
