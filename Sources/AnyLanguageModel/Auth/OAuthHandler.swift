import Foundation
import AuthenticationServices

/// Handles OAuth authentication flow for AI model providers
/// Supports PKCE OAuth 2.0 flows for Anthropic and OpenAI
/// Opens browser for user authorization and runs local HTTP server to capture callback
@MainActor
public class OAuthHandler: NSObject {
    private let logger: Logger
    private var authSession: ASWebAuthenticationSession?
    private var continuation: CheckedContinuation<OAuthTokens, Error>?
    private var codeVerifier: String?
    private var state: String?
    private var localServer: LocalOAuthServer?
    private var isOAuthCompleted: Bool = false

    public init(logger: Logger = Logger(category: "OAuth")) {
        self.logger = logger
        super.init()
    }

    /// Start OAuth authentication flow for a specific model provider
    /// - Parameter provider: Provider name (e.g., "anthropic", "openai")
    /// - Returns: OAuth tokens
    /// - Throws: OAuthError if authentication fails
    public func authenticate(provider: String) async throws -> OAuthTokens {
        logger.info("Starting OAuth flow for model provider: \(provider)")

        // Reset completion flag for new OAuth flow
        isOAuthCompleted = false

        // Get provider configuration
        let config = try ProviderOAuthConfigs.config(for: provider)

        // Extract port from callback URL
        guard let port = extractPort(from: config.callbackURL) else {
            throw OAuthError.authenticationFailed("Invalid callback URL: \(config.callbackURL)")
        }

        // Stop any existing server first
        if let oldServer = self.localServer {
            logger.debug("Stopping existing LocalOAuthServer")
            await oldServer.stop()
            try? await Task.sleep(nanoseconds: 500_000_000) // 0.5 seconds
        }

        // Create new server
        let server = LocalOAuthServer(port: port, logger: Logger(category: "LocalOAuthServer"))
        self.localServer = server

        return try await withCheckedThrowingContinuation { continuation in
            self.continuation = continuation

            // Build authorization URL
            guard let authURL = buildAuthorizationURL(config: config) else {
                self.isOAuthCompleted = true
                continuation.resume(throwing: OAuthError.authenticationFailed("Failed to build authorization URL"))
                return
            }

            logger.info("Starting local OAuth callback server on port \(port)")

            // Start server to handle OAuth callback
            Task {
                do {
                    try await server.start { [weak self] code, receivedState in
                        guard let self = self else { return }

                        Task { @MainActor in
                            self.logger.info("Received OAuth callback with code and state")

                            // Validate state parameter
                            guard receivedState == self.state else {
                                self.logger.error("State mismatch: expected \(self.state ?? "nil"), got \(receivedState)")

                                self.isOAuthCompleted = true
                                // Don't call cancel() - let session complete naturally
                                self.authSession = nil

                                Task { await server.stop() }

                                self.continuation?.resume(throwing: OAuthError.authenticationFailed("State parameter mismatch"))
                                return
                            }

                            // Exchange code for tokens
                            Task {
                                do {
                                    let tokens = try await self.exchangeCodeForTokens(
                                        code: code,
                                        config: config
                                    )

                                    // SUCCESS!
                                    await MainActor.run {
                                        self.logger.info("OAuth successful - dismissing browser")
                                        self.isOAuthCompleted = true
                                        // Don't call cancel() - it triggers the completion handler which causes crash
                                        // Just set to nil and let the session complete naturally
                                        self.authSession = nil
                                    }

                                    self.continuation?.resume(returning: tokens)

                                } catch {
                                    await MainActor.run {
                                        self.isOAuthCompleted = true
                                        // Don't call cancel() - let session complete naturally
                                        self.authSession = nil
                                    }
                                    Task { await server.stop() }

                                    self.continuation?.resume(throwing: error)
                                }
                            }
                        }
                    }
                } catch {
                    await MainActor.run {
                        self.logger.error("Failed to start local OAuth server: \(error)")
                        self.isOAuthCompleted = true
                        self.continuation?.resume(throwing: OAuthError.authenticationFailed("Failed to start local OAuth server: \(error.localizedDescription)"))
                    }
                }
            }

            // Give server a moment to start
            Task {
                try? await Task.sleep(nanoseconds: 500_000_000) // 0.5 seconds

                // Open browser for user authorization
                self.logger.info("Opening authorization URL in browser")

                authSession = ASWebAuthenticationSession(
                    url: authURL,
                    callbackURLScheme: config.callbackScheme
                ) { [weak self] _, error in
                    guard let self = self else { return }

                    // Must run on main actor since ASWebAuthenticationSession callbacks can be on any thread
                    Task { @MainActor in
                        // We use LocalOAuthServer to handle the callback
                        // Only handle errors if OAuth hasn't already completed
                        guard !self.isOAuthCompleted else {
                            self.logger.debug("ASWebAuthenticationSession callback ignored - OAuth already completed")
                            return
                        }

                        if let error = error {
                            if (error as NSError).code == ASWebAuthenticationSessionError.canceledLogin.rawValue {
                                self.logger.info("User canceled OAuth login")
                                self.isOAuthCompleted = true

                                Task {
                                    await server.stop()
                                }

                                self.continuation?.resume(throwing: OAuthError.cancelled)
                            }
                        }
                    }
                }

                authSession?.presentationContextProvider = self
                authSession?.prefersEphemeralWebBrowserSession = false

                if !authSession!.start() {
                    self.logger.error("Failed to start authentication session")
                    self.isOAuthCompleted = true
                    continuation.resume(throwing: OAuthError.authenticationFailed("Failed to start authentication session"))
                    Task { await server.stop() }
                }
            }
        }
    }

    /// Extract port number from callback URL
    private func extractPort(from url: String) -> UInt16? {
        guard let urlComponents = URLComponents(string: url),
              let port = urlComponents.port else {
            return nil
        }
        return UInt16(port)
    }

    /// Build authorization URL with PKCE parameters
    private func buildAuthorizationURL(config: ProviderOAuthConfig) -> URL? {
        guard var components = URLComponents(string: config.authURL) else {
            return nil
        }

        // Generate state parameter for CSRF protection
        state = PKCEHelper.generateCodeVerifier()

        var queryItems = [
            URLQueryItem(name: "client_id", value: config.clientId),
            URLQueryItem(name: "redirect_uri", value: config.callbackURL),
            URLQueryItem(name: "response_type", value: "code"),
            URLQueryItem(name: "scope", value: config.scopes.joined(separator: " ")),
            URLQueryItem(name: "state", value: state)
        ]

        // Add PKCE parameters if required
        if config.requiresPKCE {
            codeVerifier = PKCEHelper.generateCodeVerifier()
            let codeChallenge = PKCEHelper.generateCodeChallenge(from: codeVerifier!)

            queryItems.append(URLQueryItem(name: "code_challenge", value: codeChallenge))
            queryItems.append(URLQueryItem(name: "code_challenge_method", value: "S256"))
        }

        components.queryItems = queryItems
        return components.url
    }

    /// Exchange authorization code for access tokens
    private func exchangeCodeForTokens(code: String, config: ProviderOAuthConfig) async throws -> OAuthTokens {
        logger.info("Exchanging authorization code for tokens")

        var request = URLRequest(url: URL(string: config.tokenURL)!)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")

        // Build token request parameters
        var tokenParams: [String: String] = [
            "grant_type": "authorization_code",
            "code": code,
            "client_id": config.clientId,
            "redirect_uri": config.callbackURL
        ]

        // Add PKCE code_verifier if used
        if config.requiresPKCE, let verifier = codeVerifier {
            tokenParams["code_verifier"] = verifier
        }

        // Add state parameter for Anthropic (required by their API)
        if config.tokenURL.contains("anthropic.com"), let stateValue = state {
            tokenParams["state"] = stateValue
        }

        request.httpBody = try JSONSerialization.data(withJSONObject: tokenParams)

        // Retry logic with exponential backoff
        let maxRetries = 3
        var lastError: Error?

        for attempt in 1...maxRetries {
            do {
                let (data, response) = try await URLSession.shared.data(for: request)

                guard let httpResponse = response as? HTTPURLResponse else {
                    throw OAuthError.networkError(NSError(domain: "OAuthHandler", code: -1))
                }

                // Check for retryable status codes
                let isRetryable = httpResponse.statusCode == 429 || httpResponse.statusCode >= 500

                guard httpResponse.statusCode == 200 else {
                    let errorMessage = String(data: data, encoding: .utf8) ?? "Unknown error"

                    if isRetryable && attempt < maxRetries {
                        logger.warning("Token exchange failed with status \(httpResponse.statusCode), retrying (attempt \(attempt)/\(maxRetries))...")
                        lastError = OAuthError.authenticationFailed("Token exchange failed: \(errorMessage)")

                        // Exponential backoff: 1s, 2s, 4s
                        let delay = UInt64(pow(2.0, Double(attempt - 1)) * 1_000_000_000)
                        try await Task.sleep(nanoseconds: delay)
                        continue
                    }

                    logger.error("Token exchange failed: \(errorMessage)")
                    throw OAuthError.authenticationFailed("Token exchange failed: \(errorMessage)")
                }

                // Parse token response
                let decoder = JSONDecoder()
                let tokens = try decoder.decode(OAuthTokens.self, from: data)

                logger.info("Successfully obtained OAuth tokens")

                // Clear sensitive data
                codeVerifier = nil
                state = nil

                return tokens

            } catch let error as DecodingError {
                logger.error("Failed to decode token response: \(error)")
                throw OAuthError.authenticationFailed("Invalid token response format")

            } catch {
                lastError = error

                if attempt < maxRetries {
                    logger.warning("Network error during token exchange, retrying (attempt \(attempt)/\(maxRetries))...")

                    let delay = UInt64(pow(2.0, Double(attempt - 1)) * 1_000_000_000)
                    try await Task.sleep(nanoseconds: delay)
                    continue
                }
            }
        }

        // All retries exhausted
        logger.error("Token exchange failed after \(maxRetries) attempts")
        throw lastError ?? OAuthError.authenticationFailed("Token exchange failed after \(maxRetries) attempts")
    }
}

// MARK: - ASWebAuthenticationPresentationContextProviding

extension OAuthHandler: ASWebAuthenticationPresentationContextProviding {
    public func presentationAnchor(for session: ASWebAuthenticationSession) -> ASPresentationAnchor {
        return ASPresentationAnchor()
    }
}
