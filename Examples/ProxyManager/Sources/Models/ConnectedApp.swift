import Foundation

struct ConnectedApp: Identifiable, Equatable {
    let id: String
    let appName: String
    let bundleId: String
    let deviceName: String
    let provider: String
    let model: String
    let connectedAt: String
    let sessionCount: Int
    let lastActivity: String?

    var displayName: String {
        "\(appName) (\(deviceName))"
    }

    var formattedConnectionTime: String {
        guard let date = ISO8601DateFormatter().date(from: connectedAt) else {
            return "Unknown"
        }

        let formatter = RelativeDateTimeFormatter()
        formatter.unitsStyle = .abbreviated
        return formatter.localizedString(for: date, relativeTo: Date())
    }

    static func == (lhs: ConnectedApp, rhs: ConnectedApp) -> Bool {
        lhs.id == rhs.id
    }
}
