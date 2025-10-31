// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "ProxyManager",
    platforms: [
        .macOS(.v14)
    ],
    products: [
        .executable(name: "ProxyManager", targets: ["ProxyManager"])
    ],
    targets: [
        .executableTarget(
            name: "ProxyManager",
            path: "Sources/ProxyManager",
            resources: [
                .process("Resources")
            ]
        )
    ]
)
