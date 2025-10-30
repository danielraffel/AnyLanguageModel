import Foundation
import Security

/// Securely stores and retrieves OAuth tokens using the system keychain
public actor KeychainStore {
    /// Model provider for keychain storage
    public enum Provider: String, Sendable {
        case anthropic = "com.anylanguagemodel.anthropic"
        case openai = "com.anylanguagemodel.openai"

        var displayName: String {
            switch self {
            case .anthropic: return "Anthropic"
            case .openai: return "OpenAI"
            }
        }
    }

    /// Keychain errors
    public enum KeychainError: LocalizedError {
        case storeFailed(OSStatus)
        case retrieveFailed(OSStatus)
        case deleteFailed(OSStatus)
        case invalidToken
        case notFound

        public var errorDescription: String? {
            switch self {
            case .storeFailed(let status):
                return "Failed to store token in keychain (status: \(status))"
            case .retrieveFailed(let status):
                return "Failed to retrieve token from keychain (status: \(status))"
            case .deleteFailed(let status):
                return "Failed to delete token from keychain (status: \(status))"
            case .invalidToken:
                return "Invalid token format"
            case .notFound:
                return "No token found in keychain"
            }
        }
    }

    public init() {}

    /// Store OAuth tokens for a specific model provider
    /// - Parameters:
    ///   - tokens: OAuth tokens to store
    ///   - provider: Provider name (e.g., .anthropic, .openai)
    /// - Throws: KeychainError if storage fails
    public func store(_ tokens: OAuthTokens, for provider: Provider) throws {
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .iso8601
        let data = try encoder.encode(tokens)

        // Delete existing item first
        try? delete(for: provider)

        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: provider.rawValue,
            kSecAttrAccount as String: provider.rawValue,
            kSecValueData as String: data,
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlock
        ]

        let status = SecItemAdd(query as CFDictionary, nil)

        guard status == errSecSuccess else {
            throw KeychainError.storeFailed(status)
        }
    }

    /// Retrieve OAuth tokens for a specific model provider
    /// - Parameter provider: Provider name (e.g., .anthropic, .openai)
    /// - Returns: OAuth tokens if found, nil otherwise
    /// - Throws: KeychainError if retrieval fails
    public func retrieve(for provider: Provider) throws -> OAuthTokens? {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: provider.rawValue,
            kSecAttrAccount as String: provider.rawValue,
            kSecReturnData as String: true,
            kSecMatchLimit as String: kSecMatchLimitOne
        ]

        var result: AnyObject?
        let status = SecItemCopyMatching(query as CFDictionary, &result)

        if status == errSecItemNotFound {
            return nil
        }

        guard status == errSecSuccess else {
            throw KeychainError.retrieveFailed(status)
        }

        guard let data = result as? Data else {
            throw KeychainError.invalidToken
        }

        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .iso8601
        return try decoder.decode(OAuthTokens.self, from: data)
    }

    /// Delete OAuth tokens for a specific model provider
    /// - Parameter provider: Provider name (e.g., .anthropic, .openai)
    /// - Throws: KeychainError if deletion fails
    public func delete(for provider: Provider) throws {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: provider.rawValue,
            kSecAttrAccount as String: provider.rawValue
        ]

        let status = SecItemDelete(query as CFDictionary)

        guard status == errSecSuccess || status == errSecItemNotFound else {
            throw KeychainError.deleteFailed(status)
        }
    }

    /// Check if OAuth tokens exist for a specific model provider
    /// - Parameter provider: Provider name (e.g., .anthropic, .openai)
    /// - Returns: True if credentials are stored for the provider
    public func exists(for provider: Provider) -> Bool {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: provider.rawValue,
            kSecAttrAccount as String: provider.rawValue,
            kSecMatchLimit as String: kSecMatchLimitOne
        ]

        let status = SecItemCopyMatching(query as CFDictionary, nil)
        return status == errSecSuccess
    }

    /// Get all model providers that have stored credentials
    /// - Returns: Array of provider names that have credentials in keychain
    public func getAllProviders() -> [Provider] {
        var providers: [Provider] = []

        for provider in [Provider.anthropic, Provider.openai] {
            if exists(for: provider) {
                providers.append(provider)
            }
        }

        return providers
    }
}
