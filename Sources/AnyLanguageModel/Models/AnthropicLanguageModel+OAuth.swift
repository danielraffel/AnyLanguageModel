import Foundation

// MARK: - OAuth Authentication

extension AnthropicLanguageModel {
    /// Creates an Anthropic language model using OAuth authentication.
    ///
    /// On first call, this will:
    /// 1. Start a local OAuth callback server on port 52819
    /// 2. Open a browser for user authorization at claude.ai
    /// 3. Exchange the authorization code for an access token
    /// 4. Store the token securely in the system keychain
    ///
    /// On subsequent calls, it retrieves the cached token from keychain and only
    /// triggers a new OAuth flow if the token is expired or `forceReauth` is true.
    ///
    /// ## Example
    /// ```swift
    /// // First time: triggers OAuth flow (opens browser)
    /// let model = try await AnthropicLanguageModel.withOAuth(
    ///     model: "claude-sonnet-4-5-20250929"
    /// )
    ///
    /// let session = LanguageModelSession(model: model)
    /// let response = try await session.respond {
    ///     Prompt("What's the weather like?")
    /// }
    ///
    /// // Subsequent calls: uses cached token
    /// let model = try await AnthropicLanguageModel.withOAuth(
    ///     model: "claude-sonnet-4-5-20250929"
    /// )
    /// ```
    ///
    /// ## Benefits
    /// - ✅ No API keys in code or environment variables
    /// - ✅ Tokens stored securely in system keychain
    /// - ✅ Automatic token caching and reuse
    /// - ✅ Organization-scoped access
    /// - ✅ Works across debug/release builds
    ///
    /// - Parameters:
    ///   - model: The model identifier (e.g., "claude-sonnet-4-5-20250929")
    ///   - baseURL: The base URL for the API endpoint. Defaults to Anthropic's official API.
    ///   - apiVersion: The API version to use. Defaults to `2023-06-01`.
    ///   - betas: Optional beta version(s) of the API to use.
    ///   - session: The URL session to use for network requests.
    ///   - forceReauth: Force new OAuth flow even if valid token exists. Default is false.
    /// - Returns: Configured AnthropicLanguageModel
    /// - Throws: `OAuthError` if authentication fails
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

        // Need to authenticate (token missing, expired, or forceReauth requested)
        let handler = OAuthHandler(logger: Logger(category: "OAuth"))
        let tokens = try await handler.authenticate(provider: "anthropic")

        // Store tokens in keychain for future use
        try await keychain.store(tokens, for: provider)

        return AnthropicLanguageModel(
            baseURL: baseURL,
            apiKey: tokens.accessToken,
            apiVersion: apiVersion,
            betas: betas,
            model: model,
            session: session
        )
    }

    /// Disconnect OAuth session and clear stored tokens from keychain.
    ///
    /// This removes the OAuth access token from the system keychain. The next call to
    /// `withOAuth()` will trigger a new OAuth flow.
    ///
    /// ## Example
    /// ```swift
    /// // Disconnect and clear tokens
    /// try await AnthropicLanguageModel.disconnectOAuth()
    ///
    /// // Next withOAuth() call will trigger new OAuth flow
    /// let model = try await AnthropicLanguageModel.withOAuth(
    ///     model: "claude-sonnet-4-5-20250929"
    /// )
    /// ```
    ///
    /// - Throws: `KeychainStore.KeychainError` if token deletion fails
    @MainActor
    public static func disconnectOAuth() async throws {
        let keychain = KeychainStore()
        try await keychain.delete(for: .anthropic)
    }

    /// Check if OAuth tokens are stored in keychain for Anthropic.
    ///
    /// This can be used to determine if the user has previously authenticated
    /// and whether `withOAuth()` will trigger a new OAuth flow or use cached tokens.
    ///
    /// ## Example
    /// ```swift
    /// if await AnthropicLanguageModel.isOAuthConnected() {
    ///     print("Already authenticated, will use cached token")
    /// } else {
    ///     print("Not authenticated, will trigger OAuth flow")
    /// }
    ///
    /// let model = try await AnthropicLanguageModel.withOAuth(
    ///     model: "claude-sonnet-4-5-20250929"
    /// )
    /// ```
    ///
    /// - Returns: True if OAuth tokens exist in keychain
    @MainActor
    public static func isOAuthConnected() async -> Bool {
        let keychain = KeychainStore()
        return await keychain.exists(for: .anthropic)
    }
}
