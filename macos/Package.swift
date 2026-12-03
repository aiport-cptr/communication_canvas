// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "CommunicationCanvas",
    platforms: [.macOS(.v13)],
    products: [
        .executable(name: "CommunicationCanvas", targets: ["CommunicationCanvas"])
    ],
    targets: [
        .executableTarget(
            name: "CommunicationCanvas",
            path: "Sources/CommunicationCanvas",
            linkerSettings: [
                .linkedFramework("AVFoundation"),
                .linkedFramework("CoreMedia"),
                .linkedFramework("ScreenCaptureKit"),
                .linkedFramework("SwiftUI")
            ]
        )
    ]
)
