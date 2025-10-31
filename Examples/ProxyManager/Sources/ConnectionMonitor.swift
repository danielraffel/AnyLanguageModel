import Foundation

class ConnectionMonitor {
    private var timer: Timer?
    private let proxyBaseURL: String
    private var isMonitoring = false

    var onConnectionsUpdate: (([ConnectedApp]) -> Void)?

    init(proxyBaseURL: String = "http://localhost:3000") {
        self.proxyBaseURL = proxyBaseURL
    }

    func startMonitoring() {
        guard !isMonitoring else { return }

        isMonitoring = true

        // Initial fetch
        fetchConnections()

        // Poll every 5 seconds
        timer = Timer.scheduledTimer(withTimeInterval: 5.0, repeats: true) { [weak self] _ in
            self?.fetchConnections()
        }
    }

    func stopMonitoring() {
        isMonitoring = false
        timer?.invalidate()
        timer = nil
    }

    private func fetchConnections() {
        guard let url = URL(string: "\(proxyBaseURL)/connections/list") else { return }

        let task = URLSession.shared.dataTask(with: url) { [weak self] data, response, error in
            guard let data = data, error == nil else {
                print("Error fetching connections: \(error?.localizedDescription ?? "unknown")")
                return
            }

            do {
                let result = try JSONDecoder().decode(ConnectionsResponse.self, from: data)
                let apps = result.connections.map { connection in
                    ConnectedApp(
                        id: connection.bundle_id,
                        appName: connection.app_name,
                        bundleId: connection.bundle_id,
                        deviceName: connection.device_name,
                        provider: connection.provider ?? "",
                        model: connection.model ?? "",
                        connectedAt: connection.connected_at,
                        sessionCount: connection.session_count,
                        lastActivity: connection.last_activity
                    )
                }

                DispatchQueue.main.async {
                    self?.onConnectionsUpdate?(apps)
                }
            } catch {
                print("Error decoding connections: \(error)")
            }
        }

        task.resume()
    }
}

// MARK: - Response Models

private struct ConnectionsResponse: Codable {
    let connections: [ConnectionData]
    let total_connections: Int
}

private struct ConnectionData: Codable {
    let app_name: String
    let bundle_id: String
    let device_name: String
    let provider: String?
    let model: String?
    let connected_at: String
    let session_count: Int
    let last_activity: String?
}
