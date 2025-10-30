import Foundation
import Network

/// Local HTTP server that runs on iOS/macOS to receive OAuth callbacks
///
/// This server starts on a specific port, handles ONE OAuth callback request, then shuts down.
/// This allows ASWebAuthenticationSession to redirect to `http://localhost:PORT/callback`
/// and have the iOS/macOS app receive the authorization code without requiring a proxy server.
///
/// ## Usage
/// ```swift
/// let server = LocalOAuthServer(port: 52819, logger: logger)
/// try await server.start { code, state in
///     // Validate state and exchange code for tokens
/// }
/// // Server automatically shuts down after handling the callback
/// ```
public actor LocalOAuthServer {
    private var listener: NWListener?
    private var connection: NWConnection?
    private let port: UInt16
    private let logger: Logger

    /// Callback when authorization code is received from OAuth provider
    private var onCodeReceived: (@Sendable (String, String) -> Void)?

    /// Initialize local OAuth callback server
    /// - Parameters:
    ///   - port: Port to listen on (e.g., 52819 for Anthropic)
    ///   - logger: Logger instance for debugging
    public init(port: UInt16, logger: Logger) {
        self.port = port
        self.logger = logger
    }

    /// Start server and wait for ONE OAuth callback
    ///
    /// The server will:
    /// 1. Start listening on the specified port
    /// 2. Wait for ONE HTTP request (the OAuth callback)
    /// 3. Parse the authorization code and state from the callback URL
    /// 4. Send a success HTML page to the browser
    /// 5. Call the onCodeReceived callback with code and state
    /// 6. Automatically shut down
    /// 7. Timeout after 5 minutes if no callback received
    ///
    /// - Parameter onCodeReceived: Callback invoked when code is received (code, state)
    /// - Throws: Error if server cannot start
    public func start(onCodeReceived: @escaping @Sendable (String, String) -> Void) throws {
        self.onCodeReceived = onCodeReceived

        // Stop any existing listener first to ensure port is released
        if listener != nil {
            logger.debug("Stopping existing listener before starting new one")
            stop()
        }

        let params = NWParameters.tcp
        params.allowLocalEndpointReuse = true  // Allow reusing the port
        params.includePeerToPeer = true        // Allow localhost connections

        // Enable SO_REUSEADDR at the protocol level for immediate port reuse
        if let tcpOptions = params.defaultProtocolStack.transportProtocol as? NWProtocolTCP.Options {
            tcpOptions.enableKeepalive = false
            tcpOptions.connectionTimeout = 5
        }

        // Create listener with error handling
        do {
            listener = try NWListener(using: params, on: NWEndpoint.Port(rawValue: port)!)
        } catch {
            logger.error("Failed to create listener on port \(port): \(error)")
            throw OAuthError.authenticationFailed("Port \(port) is unavailable. Please wait a moment and try again.")
        }

        listener?.newConnectionHandler = { [weak self] connection in
            Task { await self?.handleConnection(connection) }
        }

        listener?.start(queue: .main)
        logger.info("OAuth callback server started on port \(port)")

        // Add timeout: automatically stop server after 5 minutes if no callback received
        Task {
            try? await Task.sleep(nanoseconds: 300_000_000_000) // 5 minutes
            await self.stop()
            logger.warning("OAuth callback server timed out after 5 minutes")
        }
    }

    /// Stop server
    public func stop() {
        listener?.cancel()
        connection?.cancel()
        listener = nil
        connection = nil
        logger.info("OAuth callback server stopped")
    }

    /// Handle incoming HTTP connection
    private func handleConnection(_ connection: NWConnection) {
        self.connection = connection
        connection.start(queue: .main)

        // Read HTTP request (up to 8KB should be plenty for OAuth callback)
        connection.receive(minimumIncompleteLength: 1, maximumLength: 8192) { [weak self] data, _, _, error in
            guard let self = self else { return }

            if let error = error {
                Task {
                    await self.logger.error("Connection error: \(error)")
                    await self.stop()
                }
                return
            }

            guard let data = data else {
                Task {
                    await self.logger.error("No data received")
                    await self.stop()
                }
                return
            }

            Task {
                await self.processRequest(data: data, connection: connection)
            }
        }
    }

    /// Process HTTP request and extract OAuth callback parameters
    private func processRequest(data: Data, connection: NWConnection) {
        guard let request = String(data: data, encoding: .utf8) else {
            logger.error("Failed to decode request as UTF-8")
            sendErrorResponse(connection: connection, error: "Invalid request encoding")
            return
        }

        logger.debug("Received OAuth callback request")

        // Parse HTTP request line: GET /callback?code=...&state=... HTTP/1.1
        let lines = request.split(separator: "\r\n")
        guard let requestLine = lines.first else {
            logger.error("No request line found")
            sendErrorResponse(connection: connection, error: "Malformed request")
            return
        }

        let parts = requestLine.split(separator: " ")
        guard parts.count >= 2 else {
            logger.error("Invalid request line: \(requestLine)")
            sendErrorResponse(connection: connection, error: "Malformed request line")
            return
        }

        // Validate HTTP method (must be GET for OAuth callback)
        let method = String(parts[0])
        guard method == "GET" else {
            logger.error("Invalid HTTP method: \(method), expected GET")
            sendErrorResponse(connection: connection, error: "Invalid HTTP method")
            return
        }

        let urlPath = String(parts[1])

        // Parse query parameters (no strict path validation - providers use different paths)
        guard let url = URL(string: "http://localhost\(urlPath)"),
              let components = URLComponents(url: url, resolvingAgainstBaseURL: false) else {
            logger.error("Failed to parse callback URL: \(urlPath)")
            sendErrorResponse(connection: connection, error: "Invalid callback URL")
            return
        }

        // Check for OAuth error
        if let error = components.queryItems?.first(where: { $0.name == "error" })?.value {
            let errorDescription = components.queryItems?.first(where: { $0.name == "error_description" })?.value ?? "Unknown error"
            logger.error("OAuth error from provider: \(error) - \(errorDescription)")
            sendErrorResponse(connection: connection, error: "\(error): \(errorDescription)")
            return
        }

        // Extract code and state
        guard let code = components.queryItems?.first(where: { $0.name == "code" })?.value,
              !code.isEmpty else {
            logger.error("No authorization code in callback")
            sendErrorResponse(connection: connection, error: "Missing authorization code")
            return
        }

        guard let state = components.queryItems?.first(where: { $0.name == "state" })?.value,
              !state.isEmpty else {
            logger.error("No state parameter in callback")
            sendErrorResponse(connection: connection, error: "Missing state parameter")
            return
        }

        // Validate code and state format (URL-safe characters)
        let validPattern = "^[A-Za-z0-9._~/-]+$"
        let isCodeValid = code.range(of: validPattern, options: .regularExpression) != nil
        let isStateValid = state.range(of: validPattern, options: .regularExpression) != nil

        guard isCodeValid else {
            logger.error("Invalid authorization code format: \(code)")
            sendErrorResponse(connection: connection, error: "Invalid authorization code format")
            return
        }

        guard isStateValid else {
            logger.error("Invalid state parameter format: \(state)")
            sendErrorResponse(connection: connection, error: "Invalid state parameter format")
            return
        }

        logger.info("Successfully extracted and validated authorization code and state")

        // Send success HTML page to browser
        sendSuccessResponse(connection: connection)

        // Notify callback handler
        onCodeReceived?(code, state)

        // Shutdown after handling ONE request (delayed to allow response to be sent)
        Task {
            try? await Task.sleep(nanoseconds: 1_000_000_000) // 1 second
            await stop()
        }
    }

    /// Send success HTML page to browser
    private func sendSuccessResponse(connection: NWConnection) {
        let html = """
        <!DOCTYPE html>
        <html>
        <head>
            <title>Authentication Successful</title>
            <meta name="viewport" content="width=device-width, initial-scale=1">
            <style>
                body {
                    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif;
                    display: flex;
                    justify-content: center;
                    align-items: center;
                    min-height: 100vh;
                    margin: 0;
                    background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                }
                .container {
                    background: white;
                    border-radius: 16px;
                    padding: 48px;
                    text-align: center;
                    box-shadow: 0 10px 40px rgba(0,0,0,0.2);
                    max-width: 400px;
                }
                .checkmark {
                    width: 80px;
                    height: 80px;
                    border-radius: 50%;
                    display: block;
                    margin: 0 auto 24px;
                    background: #4CAF50;
                    position: relative;
                }
                .checkmark::after {
                    content: '✓';
                    font-size: 50px;
                    color: white;
                    position: absolute;
                    top: 50%;
                    left: 50%;
                    transform: translate(-50%, -50%);
                }
                h1 {
                    font-size: 28px;
                    margin: 0 0 16px 0;
                    color: #333;
                }
                p {
                    color: #666;
                    margin: 0 0 24px 0;
                    line-height: 1.6;
                }
                .close-button {
                    background: #667eea;
                    color: white;
                    border: none;
                    padding: 12px 32px;
                    border-radius: 8px;
                    font-size: 16px;
                    font-weight: 600;
                    cursor: pointer;
                }
                .close-button:hover {
                    background: #5568d3;
                }
            </style>
        </head>
        <body>
            <div class="container">
                <div class="checkmark"></div>
                <h1>Authentication Successful!</h1>
                <p>Your account has been connected.</p>
                <button class="close-button" onclick="window.close()">
                    You can now close this window
                </button>
            </div>
        </body>
        </html>
        """

        let response = """
        HTTP/1.1 200 OK\r
        Content-Type: text/html; charset=utf-8\r
        Content-Length: \(html.utf8.count)\r
        Connection: close\r
        \r
        \(html)
        """

        connection.send(content: response.data(using: .utf8), completion: .contentProcessed { error in
            if let error = error {
                Task {
                    self.logger.error("Failed to send response: \(error)")
                }
            }
            connection.cancel()
        })
    }

    /// Send error HTML page to browser
    private func sendErrorResponse(connection: NWConnection, error: String) {
        let html = """
        <!DOCTYPE html>
        <html>
        <head>
            <title>Authentication Failed</title>
            <meta name="viewport" content="width=device-width, initial-scale=1">
            <style>
                body {
                    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif;
                    display: flex;
                    justify-content: center;
                    align-items: center;
                    min-height: 100vh;
                    margin: 0;
                    background: linear-gradient(135deg, #f093fb 0%, #f5576c 100%);
                }
                .container {
                    background: white;
                    border-radius: 16px;
                    padding: 48px;
                    text-align: center;
                    box-shadow: 0 10px 40px rgba(0,0,0,0.2);
                    max-width: 400px;
                }
                .error-icon {
                    width: 80px;
                    height: 80px;
                    border-radius: 50%;
                    display: block;
                    margin: 0 auto 24px;
                    background: #f44336;
                    position: relative;
                }
                .error-icon::after {
                    content: '✕';
                    font-size: 50px;
                    color: white;
                    position: absolute;
                    top: 50%;
                    left: 50%;
                    transform: translate(-50%, -50%);
                }
                h1 {
                    font-size: 28px;
                    margin: 0 0 16px 0;
                    color: #333;
                }
                p {
                    color: #666;
                    margin: 0 0 8px 0;
                    line-height: 1.6;
                }
                .error-details {
                    background: #f5f5f5;
                    padding: 12px;
                    border-radius: 8px;
                    font-size: 14px;
                    color: #d32f2f;
                    margin: 16px 0 24px 0;
                    word-break: break-word;
                }
                .close-button {
                    background: #f44336;
                    color: white;
                    border: none;
                    padding: 12px 32px;
                    border-radius: 8px;
                    font-size: 16px;
                    font-weight: 600;
                    cursor: pointer;
                }
                .close-button:hover {
                    background: #d32f2f;
                }
            </style>
        </head>
        <body>
            <div class="container">
                <div class="error-icon"></div>
                <h1>Authentication Failed</h1>
                <p>We couldn't connect your account.</p>
                <div class="error-details">\(error)</div>
                <button class="close-button" onclick="window.close()">
                    Close this window
                </button>
            </div>
        </body>
        </html>
        """

        let response = """
        HTTP/1.1 400 Bad Request\r
        Content-Type: text/html; charset=utf-8\r
        Content-Length: \(html.utf8.count)\r
        Connection: close\r
        \r
        \(html)
        """

        connection.send(content: response.data(using: .utf8), completion: .contentProcessed { error in
            if let error = error {
                Task {
                    self.logger.error("Failed to send error response: \(error)")
                }
            }
            connection.cancel()
        })
    }
}
