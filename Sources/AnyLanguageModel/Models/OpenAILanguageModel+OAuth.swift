import Foundation

// MARK: - OAuth Authentication

extension OpenAILanguageModel {
    /// Creates an OpenAI language model using OAuth authentication.
    ///
    /// On first call, this will:
    /// 1. Start a local OAuth callback server on port 1455
    /// 2. Open a browser for user authorization at auth.openai.com
    /// 3. Exchange the authorization code for an access token
    /// 4. Store the token securely in the system keychain
    ///
    /// On subsequent calls, it retrieves the cached token from keychain and only
    /// triggers a new OAuth flow if the token is expired or `forceReauth` is true.
    ///
    /// ## Example
    /// ```swift
    /// // First time: triggers OAuth flow (opens browser)
    /// let model = try await OpenAILanguageModel.withOAuth(
    ///     model: "gpt-4o-mini"
    /// )
    ///
    /// let session = LanguageModelSession(model: model)
    /// let response = try await session.respond {
    ///     Prompt("What's the weather like?")
    /// }
    ///
    /// // Subsequent calls: uses cached token
    /// let model = try await OpenAILanguageModel.withOAuth(
    ///     model: "gpt-4o-mini"
    /// )
    /// ```
    ///
    /// ## Benefits
    /// - ✅ No API keys in code or environment variables
    /// - ✅ Tokens stored securely in system keychain
    /// - ✅ Automatic token caching and reuse
    /// - ✅ Works across debug/release builds
    /// - ✅ Supports refresh tokens for extended access
    ///
    /// - Parameters:
    ///   - model: The model identifier (e.g., "gpt-4o-mini", "gpt-4o")
    ///   - baseURL: The base URL for the API endpoint. Defaults to OpenAI's official API.
    ///   - apiVariant: The API variant to use. Defaults to `.chatCompletions`.
    ///   - session: The URL session to use for network requests.
    ///   - forceReauth: Force new OAuth flow even if valid token exists. Default is false.
    /// - Returns: Configured OpenAILanguageModel
    /// - Throws: `OAuthError` if authentication fails
    @MainActor
    public static func withOAuth(
        model: String,
        baseURL: URL = defaultBaseURL,
        apiVariant: APIVariant = .chatCompletions,
        session: URLSession = URLSession(configuration: .default),
        forceReauth: Bool = false
    ) async throws -> OpenAILanguageModel {
        let keychain = KeychainStore()
        let provider = KeychainStore.Provider.openai

        // Check for existing valid token
        if !forceReauth,
           let tokens = try await keychain.retrieve(for: provider),
           !tokens.isExpired {
            // Use cached token
            return OpenAILanguageModel(
                baseURL: baseURL,
                apiKey: tokens.accessToken,
                model: model,
                apiVariant: apiVariant,
                session: session
            )
        }

        // Need to authenticate (token missing, expired, or forceReauth requested)
        let handler = OAuthHandler(logger: Logger(category: "OAuth"))
        let tokens = try await handler.authenticate(provider: "openai")

        // Store tokens in keychain for future use
        try await keychain.store(tokens, for: provider)

        return OpenAILanguageModel(
            baseURL: baseURL,
            apiKey: tokens.accessToken,
            model: model,
            apiVariant: apiVariant,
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
    /// try await OpenAILanguageModel.disconnectOAuth()
    ///
    /// // Next withOAuth() call will trigger new OAuth flow
    /// let model = try await OpenAILanguageModel.withOAuth(
    ///     model: "gpt-4o-mini"
    /// )
    /// ```
    ///
    /// - Throws: `KeychainStore.KeychainError` if token deletion fails
    @MainActor
    public static func disconnectOAuth() async throws {
        let keychain = KeychainStore()
        try await keychain.delete(for: .openai)
    }

    /// Check if OAuth tokens are stored in keychain for OpenAI.
    ///
    /// This can be used to determine if the user has previously authenticated
    /// and whether `withOAuth()` will trigger a new OAuth flow or use cached tokens.
    ///
    /// ## Example
    /// ```swift
    /// if await OpenAILanguageModel.isOAuthConnected() {
    ///     print("Already authenticated, will use cached token")
    /// } else {
    ///     print("Not authenticated, will trigger OAuth flow")
    /// }
    ///
    /// let model = try await OpenAILanguageModel.withOAuth(
    ///     model: "gpt-4o-mini"
    /// )
    /// ```
    ///
    /// - Returns: True if OAuth tokens exist in keychain
    @MainActor
    public static func isOAuthConnected() async -> Bool {
        let keychain = KeychainStore()
        return await keychain.exists(for: .openai)
    }
}
