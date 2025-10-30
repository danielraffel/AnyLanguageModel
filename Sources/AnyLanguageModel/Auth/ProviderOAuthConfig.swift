import Foundation

/// Configuration for OAuth authentication with different AI model providers
public struct ProviderOAuthConfig: Sendable {
    /// OAuth client ID
    public let clientId: String

    /// Authorization URL
    public let authURL: String

    /// Token exchange URL
    public let tokenURL: String

    /// OAuth scopes
    public let scopes: [String]

    /// Whether the provider requires PKCE (Proof Key for Code Exchange)
    public let requiresPKCE: Bool

    /// Full callback URL (e.g., "http://localhost:52819/callback")
    public let callbackURL: String

    /// Callback URL scheme for ASWebAuthenticationSession (e.g., "http")
    public let callbackScheme: String

    /// Initialize OAuth configuration
    public init(
        clientId: String,
        authURL: String,
        tokenURL: String,
        scopes: [String],
        requiresPKCE: Bool,
        callbackURL: String,
        callbackScheme: String
    ) {
        self.clientId = clientId
        self.authURL = authURL
        self.tokenURL = tokenURL
        self.scopes = scopes
        self.requiresPKCE = requiresPKCE
        self.callbackURL = callbackURL
        self.callbackScheme = callbackScheme
    }
}

/// Provider-specific OAuth configurations for AI model providers
public struct ProviderOAuthConfigs {
    /// Anthropic OAuth configuration
    /// Uses localhost callback that's already registered with Claude Code OAuth app
    public static let anthropic = ProviderOAuthConfig(
        clientId: "9d1c250a-e61b-44d9-88ed-5944d1962f5e",
        authURL: "https://claude.ai/oauth/authorize",
        tokenURL: "https://console.anthropic.com/v1/oauth/token",
        scopes: ["org:create_api_key", "user:profile", "user:inference"],
        requiresPKCE: true,
        callbackURL: "http://localhost:52819/callback",
        callbackScheme: "http"
    )

    /// OpenAI OAuth configuration
    /// Uses localhost callback that's already registered with Codex OAuth app
    public static let openai = ProviderOAuthConfig(
        clientId: "app_EMoamEEZ73f0CkXaXp7hrann",
        authURL: "https://auth.openai.com/oauth/authorize",
        tokenURL: "https://auth.openai.com/oauth/token",
        scopes: ["openid", "email", "profile", "offline_access"],
        requiresPKCE: true,
        callbackURL: "http://localhost:1455/auth/callback",
        callbackScheme: "http"
    )

    /// Get OAuth configuration for a specific model provider
    /// - Parameter provider: Provider name (case-insensitive)
    /// - Returns: OAuth configuration for the provider
    /// - Throws: OAuthError if provider is not supported
    public static func config(for provider: String) throws -> ProviderOAuthConfig {
        switch provider.lowercased() {
        case "anthropic", "claude":
            return anthropic
        case "openai", "gpt":
            return openai
        default:
            throw OAuthError.providerNotSupported(provider)
        }
    }

    /// List of all supported model providers
    public static var supportedProviders: [String] {
        return ["anthropic", "openai"]
    }
}
