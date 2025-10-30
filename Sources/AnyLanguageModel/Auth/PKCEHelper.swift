import Foundation
import CryptoKit

/// PKCE (Proof Key for Code Exchange) utilities for OAuth 2.0
/// Implements RFC 7636 for secure authorization code exchange without client secrets
public struct PKCEHelper: Sendable {

    // MARK: - Code Verifier Generation

    /// Generate a secure random code verifier
    ///
    /// The code verifier is a cryptographically random string using the characters [A-Z] / [a-z] / [0-9] / "-" / "." / "_" / "~"
    /// with a minimum length of 43 characters and a maximum length of 128 characters.
    ///
    /// - Returns: Base64URL-encoded random string (43-128 characters)
    public static func generateCodeVerifier() -> String {
        // Generate 32 random bytes (will result in 43 characters when base64url encoded)
        var bytes = [UInt8](repeating: 0, count: 32)
        _ = SecRandomCopyBytes(kSecRandomDefault, bytes.count, &bytes)
        return Data(bytes).base64URLEncodedString()
    }

    // MARK: - Code Challenge Generation

    /// Generate code challenge from verifier using SHA256
    ///
    /// The code challenge is the Base64URL encoding of the SHA256 hash of the code verifier.
    /// This is the "S256" challenge method as defined in RFC 7636.
    ///
    /// - Parameter verifier: Code verifier string
    /// - Returns: Base64URL-encoded SHA256 hash of the verifier
    public static func generateCodeChallenge(from verifier: String) -> String {
        guard let data = verifier.data(using: .utf8) else {
            return ""
        }
        let hash = SHA256.hash(data: data)
        return Data(hash).base64URLEncodedString()
    }

    // MARK: - PKCE Parameter Generation

    /// Generate both code verifier and challenge in one call
    ///
    /// This is a convenience method that generates both the verifier and challenge.
    /// The verifier should be stored securely and sent during token exchange.
    /// The challenge should be sent during authorization.
    ///
    /// - Returns: Tuple containing (verifier, challenge)
    public static func generatePKCEPair() -> (verifier: String, challenge: String) {
        let verifier = generateCodeVerifier()
        let challenge = generateCodeChallenge(from: verifier)
        return (verifier, challenge)
    }
}

// MARK: - Base64URL Encoding Extension

/// Extension to handle Base64URL encoding (different from standard Base64)
/// Base64URL replaces + with -, / with _, and removes padding (=)
extension Data {
    /// Convert data to Base64URL-encoded string
    ///
    /// Base64URL encoding is a URL-safe variant of Base64 encoding that:
    /// - Replaces '+' with '-'
    /// - Replaces '/' with '_'
    /// - Removes padding characters ('=')
    ///
    /// - Returns: Base64URL-encoded string
    func base64URLEncodedString() -> String {
        return base64EncodedString()
            .replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "=", with: "")
    }
}
