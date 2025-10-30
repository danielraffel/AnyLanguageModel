# Implementation Guide: Keychain Authentication

This document provides a detailed implementation plan for adding keychain-based authentication to AnyLanguageModel.

## Branch Strategy

Create a feature branch for this work:
```bash
git checkout -b feature/keychain-auth
```

## Implementation Steps

### Step 1: Create Auth Infrastructure

#### 1.1 Create Directory Structure
```bash
mkdir -p Sources/AnyLanguageModel/Auth
mkdir -p Tests/AnyLanguageModelTests/Auth
```

#### 1.2 Implement KeychainTokenProvider

**File**: `Sources/AnyLanguageModel/Auth/KeychainTokenProvider.swift`

Key implementation details:
- Use `Security` framework for keychain operations
- Support iOS 17.0+, macOS 14.0+, visionOS 1.0+ (matching package requirements)
- Implement proper error handling with descriptive error types
- Add thread safety for concurrent access
- Support sandboxed apps

```swift
import Security
import Foundation

/// Securely stores and retrieves API tokens using the system keychain
public actor KeychainTokenProvider: Sendable {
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

    private let provider: Provider
    private let accessGroup: String?

    /// Creates a keychain token provider
    /// - Parameters:
    ///   - provider: The API provider to store tokens for
    ///   - accessGroup: Optional keychain access group for sharing between apps
    public init(provider: Provider, accessGroup: String? = nil) {
        self.provider = provider
        self.accessGroup = accessGroup
    }

    // Implementation continues...
}
```

#### 1.3 Add Keychain Errors

```swift
public enum KeychainError: Error, LocalizedError {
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
```

### Step 2: Extend Language Models

#### 2.1 Add AnthropicLanguageModel Extension

**File**: `Sources/AnyLanguageModel/Models/AnthropicLanguageModel.swift`

Add to existing file:

```swift
// MARK: - Keychain Authentication

extension AnthropicLanguageModel {
    /// Creates an Anthropic language model using keychain-stored credentials.
    ///
    /// The API key must first be stored in the keychain using `KeychainTokenProvider.store(token:)`.
    ///
    /// ```swift
    /// // One-time setup
    /// let provider = KeychainTokenProvider(provider: .anthropic)
    /// try await provider.store(token: "sk-ant-...")
    ///
    /// // Usage
    /// let model = try await AnthropicLanguageModel(
    ///     model: "claude-sonnet-4-5-20250929",
    ///     useKeychain: true
    /// )
    /// ```
    ///
    /// - Parameters:
    ///   - baseURL: The base URL for the API endpoint. Defaults to Anthropic's official API.
    ///   - model: The model identifier.
    ///   - apiVersion: The API version to use. Defaults to `2023-06-01`.
    ///   - betas: Optional beta version(s) of the API to use.
    ///   - session: The URL session to use for network requests.
    ///   - keychainAccessGroup: Optional keychain access group for sharing tokens.
    /// - Throws: `KeychainError` if token retrieval fails.
    public init(
        baseURL: URL = defaultBaseURL,
        model: String,
        apiVersion: String = defaultAPIVersion,
        betas: [String]? = nil,
        session: URLSession = URLSession(configuration: .default),
        useKeychain: Bool = true,
        keychainAccessGroup: String? = nil
    ) async throws {
        guard useKeychain else {
            fatalError("Must provide apiKey when useKeychain is false")
        }

        let provider = KeychainTokenProvider(
            provider: .anthropic,
            accessGroup: keychainAccessGroup
        )
        let token = try await provider.retrieve()

        self.init(
            baseURL: baseURL,
            apiKey: token,
            apiVersion: apiVersion,
            betas: betas,
            model: model,
            session: session
        )
    }
}
```

#### 2.2 Add OpenAILanguageModel Extension

**File**: `Sources/AnyLanguageModel/Models/OpenAILanguageModel.swift`

Similar extension following the same pattern.

### Step 3: Testing

#### 3.1 Unit Tests for Keychain Operations

**File**: `Tests/AnyLanguageModelTests/Auth/KeychainTokenProviderTests.swift`

```swift
import XCTest
@testable import AnyLanguageModel

final class KeychainTokenProviderTests: XCTestCase {
    let testToken = "test-api-key-\(UUID().uuidString)"
    var provider: KeychainTokenProvider!

    override func setUp() async throws {
        provider = KeychainTokenProvider(provider: .anthropic)
        // Clean up any existing tokens
        try? await provider.delete()
    }

    override func tearDown() async throws {
        try? await provider.delete()
    }

    func testStoreAndRetrieve() async throws {
        // Store token
        try await provider.store(token: testToken)

        // Retrieve token
        let retrieved = try await provider.retrieve()
        XCTAssertEqual(retrieved, testToken)
    }

    func testRetrieveNonExistentToken() async throws {
        // Should throw notFound error
        await XCTAssertThrowsError(try await provider.retrieve()) { error in
            XCTAssertTrue(error is KeychainError)
        }
    }

    func testDeleteToken() async throws {
        // Store token
        try await provider.store(token: testToken)

        // Delete token
        try await provider.delete()

        // Verify it's gone
        await XCTAssertThrowsError(try await provider.retrieve())
    }

    func testUpdateToken() async throws {
        // Store initial token
        try await provider.store(token: testToken)

        // Update with new token
        let newToken = "new-token-\(UUID().uuidString)"
        try await provider.store(token: newToken)

        // Verify new token is stored
        let retrieved = try await provider.retrieve()
        XCTAssertEqual(retrieved, newToken)
    }

    func testMultipleProviders() async throws {
        let anthropicProvider = KeychainTokenProvider(provider: .anthropic)
        let openaiProvider = KeychainTokenProvider(provider: .openai)

        let anthropicToken = "anthropic-\(UUID().uuidString)"
        let openaiToken = "openai-\(UUID().uuidString)"

        try await anthropicProvider.store(token: anthropicToken)
        try await openaiProvider.store(token: openaiToken)

        XCTAssertEqual(try await anthropicProvider.retrieve(), anthropicToken)
        XCTAssertEqual(try await openaiProvider.retrieve(), openaiToken)

        // Cleanup
        try await anthropicProvider.delete()
        try await openaiProvider.delete()
    }
}
```

#### 3.2 Integration Tests

**File**: `Tests/AnyLanguageModelTests/Auth/KeychainIntegrationTests.swift`

```swift
import XCTest
@testable import AnyLanguageModel

final class KeychainIntegrationTests: XCTestCase {

    func testAnthropicModelWithKeychain() async throws {
        // Skip if no token available
        guard let token = ProcessInfo.processInfo.environment["ANTHROPIC_API_KEY"] else {
            throw XCTSkip("ANTHROPIC_API_KEY not set")
        }

        // Store token in keychain
        let provider = KeychainTokenProvider(provider: .anthropic)
        try await provider.store(token: token)

        // Initialize model using keychain
        let model = try await AnthropicLanguageModel(
            model: "claude-sonnet-4-5-20250929",
            useKeychain: true
        )

        // Verify it works
        let session = LanguageModelSession(model: model)
        let response = try await session.respond {
            Prompt("Reply with just the word 'success'")
        }

        XCTAssertFalse(response.content.isEmpty)

        // Cleanup
        try await provider.delete()
    }

    func testOpenAIModelWithKeychain() async throws {
        // Skip if no token available
        guard let token = ProcessInfo.processInfo.environment["OPENAI_API_KEY"] else {
            throw XCTSkip("OPENAI_API_KEY not set")
        }

        // Store token in keychain
        let provider = KeychainTokenProvider(provider: .openai)
        try await provider.store(token: token)

        // Initialize model using keychain
        let model = try await OpenAILanguageModel(
            model: "gpt-4o-mini",
            useKeychain: true
        )

        // Verify it works
        let session = LanguageModelSession(model: model)
        let response = try await session.respond {
            Prompt("Reply with just the word 'success'")
        }

        XCTAssertFalse(response.content.isEmpty)

        // Cleanup
        try await provider.delete()
    }
}
```

### Step 4: Documentation

#### 4.1 Update README.md

Add new section after existing provider documentation:

```markdown
### Keychain Authentication (Recommended)

For improved security and user experience, store API keys in the system keychain:

#### Setup (one-time)

```swift
import AnyLanguageModel

// Store Anthropic API key
let anthropicProvider = KeychainTokenProvider(provider: .anthropic)
try await anthropicProvider.store(token: "sk-ant-...")

// Store OpenAI API key
let openaiProvider = KeychainTokenProvider(provider: .openai)
try await openaiProvider.store(token: "sk-...")
```

#### Usage

```swift
// Anthropic with keychain
let model = try await AnthropicLanguageModel(
    model: "claude-sonnet-4-5-20250929",
    useKeychain: true
)

// OpenAI with keychain
let model = try await OpenAILanguageModel(
    model: "gpt-4o-mini",
    useKeychain: true
)
```

#### Benefits
- No hardcoded API keys in source code
- Secure storage using system keychain
- Works across debug/release builds
- No environment variables needed
- Biometric protection available (optional)

#### Fallback to Environment Variables
The traditional approach continues to work:

```swift
let model = AnthropicLanguageModel(
    apiKey: ProcessInfo.processInfo.environment["ANTHROPIC_API_KEY"]!,
    model: "claude-sonnet-4-5-20250929"
)
```
```

#### 4.2 Create Setup Guide

**File**: `proposals/ai-gateway-integration/SETUP.md`

Document requirements for keychain access, entitlements, and common issues.

### Step 5: Testing & Validation

#### 5.1 Manual Testing Checklist
- [ ] Store token on iOS device
- [ ] Store token on macOS
- [ ] Retrieve token and make API call
- [ ] Update existing token
- [ ] Delete token
- [ ] Verify isolation between providers
- [ ] Test app restart (token persists)
- [ ] Test existing API key approach still works

#### 5.2 Run Test Suite
```bash
# Run all tests
swift test

# Run only auth tests
swift test --filter KeychainTokenProviderTests
swift test --filter KeychainIntegrationTests
```

### Step 6: Code Review & PR

#### 6.1 Pre-PR Checklist
- [ ] All tests passing
- [ ] Documentation updated
- [ ] No breaking changes to existing API
- [ ] Code follows existing style
- [ ] Added inline documentation
- [ ] Manual testing completed

#### 6.2 Create Pull Request

```bash
git add .
git commit -m "Add keychain-based authentication for Anthropic and OpenAI

- Implement KeychainTokenProvider with secure storage
- Add convenience initializers for keychain auth
- Maintain backward compatibility with existing API key approach
- Add comprehensive test coverage
- Update documentation and examples"

git push origin feature/keychain-auth
```

## Migration Notes

This is a **non-breaking change**. All existing code continues to work:

```swift
// ✅ Existing code works unchanged
let model = AnthropicLanguageModel(
    apiKey: "sk-ant-...",
    model: "claude-sonnet-4-5-20250929"
)

// ✅ New keychain approach available
let model = try await AnthropicLanguageModel(
    model: "claude-sonnet-4-5-20250929",
    useKeychain: true
)
```

## Future Enhancements

After initial implementation, consider:
1. SwiftUI token management view
2. Biometric authentication requirement
3. Token rotation/expiry support
4. Multi-account support
5. iCloud Keychain sync option

## Timeline Estimate

- **Phase 1** (Core): 1-2 days
- **Phase 2** (Integration): 1 day
- **Phase 3** (Testing): 1 day
- **Phase 4** (Documentation): 1 day
- **Total**: 4-5 days

## Success Criteria

- [ ] Keychain storage works on all supported platforms
- [ ] Existing tests pass without modification
- [ ] New tests achieve >90% coverage of keychain code
- [ ] Documentation is clear and includes examples
- [ ] No breaking changes to existing API
- [ ] Performance impact is negligible
