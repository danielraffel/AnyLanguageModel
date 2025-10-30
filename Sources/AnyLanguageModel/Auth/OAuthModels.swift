import Foundation

/// OAuth tokens returned from authentication
public struct OAuthTokens: Codable, Sendable {
    /// Access token for API requests
    public let accessToken: String

    /// Refresh token for obtaining new access tokens
    public let refreshToken: String?

    /// Number of seconds until the access token expires
    public let expiresIn: Int?

    /// Token type (usually "Bearer")
    public let tokenType: String?

    /// OAuth scopes granted
    public let scope: String?

    /// Timestamp when tokens were received/refreshed
    public let receivedAt: Date

    /// Organization information (Anthropic-specific)
    public let organization: OrganizationInfo?

    /// Account information
    public let account: AccountInfo?

    enum CodingKeys: String, CodingKey {
        case accessToken = "access_token"
        case refreshToken = "refresh_token"
        case expiresIn = "expires_in"
        case tokenType = "token_type"
        case scope
        case receivedAt = "received_at"
        case organization
        case account
    }

    /// Custom initializer to set receivedAt if not provided
    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        accessToken = try container.decode(String.self, forKey: .accessToken)
        refreshToken = try container.decodeIfPresent(String.self, forKey: .refreshToken)
        expiresIn = try container.decodeIfPresent(Int.self, forKey: .expiresIn)
        tokenType = try container.decodeIfPresent(String.self, forKey: .tokenType)
        scope = try container.decodeIfPresent(String.self, forKey: .scope)
        receivedAt = try container.decodeIfPresent(Date.self, forKey: .receivedAt) ?? Date()
        organization = try container.decodeIfPresent(OrganizationInfo.self, forKey: .organization)
        account = try container.decodeIfPresent(AccountInfo.self, forKey: .account)
    }

    /// Manual initializer for creating tokens programmatically
    public init(
        accessToken: String,
        refreshToken: String? = nil,
        expiresIn: Int? = nil,
        tokenType: String? = nil,
        scope: String? = nil,
        receivedAt: Date = Date(),
        organization: OrganizationInfo? = nil,
        account: AccountInfo? = nil
    ) {
        self.accessToken = accessToken
        self.refreshToken = refreshToken
        self.expiresIn = expiresIn
        self.tokenType = tokenType
        self.scope = scope
        self.receivedAt = receivedAt
        self.organization = organization
        self.account = account
    }

    /// Check if token is expired
    public var isExpired: Bool {
        guard let expiresIn = expiresIn else {
            return false  // No expiration info, assume valid
        }

        let expiresAt = receivedAt.addingTimeInterval(TimeInterval(expiresIn))
        return Date() >= expiresAt
    }

    /// Check if token will expire soon (within threshold seconds)
    /// - Parameter threshold: Seconds until expiration to consider "soon" (default: 600 = 10 minutes)
    /// - Returns: True if token will expire within threshold seconds
    public func willExpireSoon(threshold: TimeInterval = 600) -> Bool {
        guard let expiresIn = expiresIn else {
            return false
        }

        let expiresAt = receivedAt.addingTimeInterval(TimeInterval(expiresIn))
        let timeUntilExpiry = expiresAt.timeIntervalSince(Date())
        return timeUntilExpiry < threshold
    }
}

/// Organization information (Anthropic-specific)
public struct OrganizationInfo: Codable, Sendable {
    public let uuid: String
    public let name: String
}

/// Account information
public struct AccountInfo: Codable, Sendable {
    public let uuid: String
    public let emailAddress: String?

    enum CodingKeys: String, CodingKey {
        case uuid
        case emailAddress = "email_address"
    }
}

/// OAuth errors
public enum OAuthError: LocalizedError, Sendable {
    case providerNotSupported(String)
    case authenticationFailed(String)
    case networkError(Error)
    case cancelled
    case unknown(String)

    public var errorDescription: String? {
        switch self {
        case .providerNotSupported(let provider):
            return "OAuth not supported for \(provider)"
        case .authenticationFailed(let message):
            return "Authentication failed: \(message)"
        case .networkError(let error):
            return "Network error: \(error.localizedDescription)"
        case .cancelled:
            return "Authentication was cancelled"
        case .unknown(let message):
            return "Unknown error: \(message)"
        }
    }
}
