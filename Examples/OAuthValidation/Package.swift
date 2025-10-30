// swift-tools-version: 6.1
// The swift-tools-version declares the minimum version of Swift required to build this package.

import PackageDescription

let package = Package(
    name: "OAuthValidation",
    platforms: [
        .macOS(.v14),
    ],
    dependencies: [
        .package(name: "AnyLanguageModel", path: "../..")
    ],
    targets: [
        .executableTarget(
            name: "OAuthValidation",
            dependencies: [
                .product(name: "AnyLanguageModel", package: "AnyLanguageModel")
            ],
            path: "Sources"
        )
    ]
)
