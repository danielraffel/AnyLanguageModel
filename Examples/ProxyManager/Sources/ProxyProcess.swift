import Foundation

enum ProxyStatus {
    case running
    case stopped
    case error
}

struct ProxyURLs {
    let local: String
    let tailscale: String?
}

class ProxyProcess {
    private var process: Process?
    private var outputPipe: Pipe?
    private var errorPipe: Pipe?

    var status: ProxyStatus = .stopped
    var onStatusChange: ((ProxyStatus) -> Void)?
    var onURLsDiscovered: ((ProxyURLs) -> Void)?

    private let proxyPath: String
    let logFilePath: String

    private var pidFilePath: String {
        let homeDir = FileManager.default.homeDirectoryForCurrentUser.path
        return "\(homeDir)/.proxy-manager/proxy.pid"
    }

    init() {
        let homeDir = FileManager.default.homeDirectoryForCurrentUser.path

        // Path to the proxy directory
        // Try to find proxy in app bundle first, fallback to development location
        if let bundlePath = Bundle.main.resourcePath,
           FileManager.default.fileExists(atPath: "\(bundlePath)/proxy") {
            // Running as bundled app - use proxy from app Resources
            proxyPath = "\(bundlePath)/proxy"
            print("ProxyProcess init: using bundled proxy at \(proxyPath)")
        } else {
            // Development mode - use proxy from repo
            proxyPath = "\(homeDir)/Code/AnyLanguageModel/Examples/ProxyManager/proxy"
            print("ProxyProcess init: using development proxy at \(proxyPath)")
        }

        // Log file path
        let logsDir = "\(homeDir)/.proxy-manager/logs"
        try? FileManager.default.createDirectory(atPath: logsDir, withIntermediateDirectories: true)
        logFilePath = "\(logsDir)/proxy.log"

        // Clean up stale PID file on init
        cleanupStalePID()
    }

    func start() {
        guard status != .running else { return }

        // Check if uv is installed
        let uvPath = findExecutable(name: "uv")
        guard uvPath != nil else {
            print("Error: uv not found. Install with: curl -LsSf https://astral.sh/uv/install.sh | sh")
            status = .error
            onStatusChange?(.error)
            return
        }

        // Create new process
        process = Process()
        process?.currentDirectoryURL = URL(fileURLWithPath: proxyPath)

        // Set up environment
        var environment = ProcessInfo.processInfo.environment
        // Add common paths for uv
        if let path = environment["PATH"] {
            environment["PATH"] = "\(FileManager.default.homeDirectoryForCurrentUser.path)/.local/bin:\(path)"
        }
        process?.environment = environment

        // Command: uv run python -m src.proxy_server
        process?.executableURL = URL(fileURLWithPath: uvPath ?? "/usr/local/bin/uv")
        process?.arguments = ["run", "python", "-m", "src.proxy_server"]

        // Set up output pipes
        outputPipe = Pipe()
        errorPipe = Pipe()
        process?.standardOutput = outputPipe
        process?.standardError = errorPipe

        // Monitor output
        outputPipe?.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            guard !data.isEmpty, let output = String(data: data, encoding: .utf8) else { return }

            // Write to log file
            self?.appendToLog(output)

            print("PROXY: \(output)", terminator: "")
        }

        errorPipe?.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            guard !data.isEmpty, let output = String(data: data, encoding: .utf8) else { return }

            // Write to log file
            self?.appendToLog("ERROR: \(output)")

            print("PROXY ERROR: \(output)", terminator: "")
        }

        // Handle termination
        process?.terminationHandler = { [weak self] process in
            DispatchQueue.main.async {
                print("Proxy process terminated with status: \(process.terminationStatus)")
                if process.terminationStatus != 0 {
                    self?.status = .error
                    self?.onStatusChange?(.error)
                } else {
                    self?.status = .stopped
                    self?.onStatusChange?(.stopped)
                }
            }
        }

        // Launch process
        do {
            try process?.run()
            status = .running
            onStatusChange?(.running)
            print("Proxy process started")

            // Save PID to file
            if let pid = process?.processIdentifier {
                savePID(pid)
            }

            // Poll discovery endpoint to get URLs (more reliable than parsing stdout)
            pollDiscoveryEndpoint()
        } catch {
            print("Failed to start proxy: \(error)")
            status = .error
            onStatusChange?(.error)
        }
    }

    func stop() {
        print("Stopping proxy...")

        // First try to stop via our process handle
        if let process = process, process.isRunning {
            print("Terminating proxy process (PID: \(process.processIdentifier))...")
            process.terminate()

            // Give it a moment to terminate gracefully
            DispatchQueue.main.asyncAfter(deadline: .now() + 1.0) { [weak self] in
                if let proc = self?.process, proc.isRunning {
                    print("Force killing proxy process...")
                    proc.interrupt()

                    // If still running, use kill -9
                    DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { [weak self] in
                        if let pid = self?.process?.processIdentifier, proc.isRunning {
                            self?.forceKillPID(pid)
                        }
                    }
                }
            }
        }

        // Also kill any stale process from PID file
        killProcessFromPIDFile()

        // Remove PID file
        removePIDFile()

        status = .stopped
        onStatusChange?(.stopped)
        self.process = nil
    }

    func restart() {
        stop()
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.0) { [weak self] in
            self?.start()
        }
    }

    private func pollDiscoveryEndpoint() {
        // Poll the discovery endpoint to get URLs
        // Retry every 2 seconds for up to 30 seconds
        var attempts = 0
        let maxAttempts = 15

        func attemptFetch() {
            // Stop polling if proxy is no longer running
            guard self.status == .running else {
                print("Proxy stopped, canceling URL discovery")
                return
            }

            attempts += 1

            guard let url = URL(string: "http://localhost:3000/discovery/info") else { return }

            let task = URLSession.shared.dataTask(with: url) { [weak self] data, response, error in
                guard let self = self else { return }

                // Stop if proxy is no longer running
                guard self.status == .running else { return }

                guard let data = data, error == nil else {
                    // Retry if we haven't exceeded max attempts and still running
                    if attempts < maxAttempts && self.status == .running {
                        DispatchQueue.main.asyncAfter(deadline: .now() + 2.0) {
                            attemptFetch()
                        }
                    } else if attempts >= maxAttempts {
                        print("Failed to fetch discovery info after \(maxAttempts) attempts")
                    }
                    return
                }

                do {
                    let discovery = try JSONDecoder().decode(DiscoveryResponse.self, from: data)
                    let localURL = discovery.network.local.url
                    let tailscaleURL = discovery.network.tailscale?.url

                    let urls = ProxyURLs(local: localURL, tailscale: tailscaleURL)
                    DispatchQueue.main.async {
                        self.onURLsDiscovered?(urls)
                    }
                    print("URLs discovered: local=\(localURL), tailscale=\(tailscaleURL ?? "none")")
                } catch {
                    print("Failed to decode discovery info: \(error)")
                    // Retry on decode error too
                    if attempts < maxAttempts && self.status == .running {
                        DispatchQueue.main.asyncAfter(deadline: .now() + 2.0) {
                            attemptFetch()
                        }
                    }
                }
            }

            task.resume()
        }

        // Start with a small delay to let server initialize
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.0) {
            attemptFetch()
        }
    }

    private func appendToLog(_ text: String) {
        let timestamp = ISO8601DateFormatter().string(from: Date())
        let logEntry = "[\(timestamp)] \(text)"

        if let data = logEntry.data(using: .utf8) {
            if FileManager.default.fileExists(atPath: logFilePath) {
                if let fileHandle = FileHandle(forWritingAtPath: logFilePath) {
                    fileHandle.seekToEndOfFile()
                    fileHandle.write(data)
                    fileHandle.closeFile()
                }
            } else {
                try? data.write(to: URL(fileURLWithPath: logFilePath))
            }
        }
    }

    private func findExecutable(name: String) -> String? {
        // Check common locations
        let commonPaths = [
            "/usr/local/bin/\(name)",
            "/opt/homebrew/bin/\(name)",
            "\(FileManager.default.homeDirectoryForCurrentUser.path)/.local/bin/\(name)",
            "/usr/bin/\(name)"
        ]

        for path in commonPaths {
            if FileManager.default.isExecutableFile(atPath: path) {
                return path
            }
        }

        // Try to find in PATH using 'which'
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/which")
        process.arguments = [name]

        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = Pipe()

        do {
            try process.run()
            process.waitUntilExit()

            if process.terminationStatus == 0 {
                let data = pipe.fileHandleForReading.readDataToEndOfFile()
                if let path = String(data: data, encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines),
                   !path.isEmpty {
                    return path
                }
            }
        } catch {
            return nil
        }

        return nil
    }

    // MARK: - PID Management

    private func savePID(_ pid: Int32) {
        let pidString = "\(pid)"
        try? pidString.write(toFile: pidFilePath, atomically: true, encoding: .utf8)
        print("Saved PID \(pid) to \(pidFilePath)")
    }

    private func removePIDFile() {
        try? FileManager.default.removeItem(atPath: pidFilePath)
        print("Removed PID file")
    }

    private func readPIDFromFile() -> Int32? {
        guard let pidString = try? String(contentsOfFile: pidFilePath, encoding: .utf8),
              let pid = Int32(pidString.trimmingCharacters(in: .whitespacesAndNewlines)) else {
            return nil
        }
        return pid
    }

    private func isProcessRunning(_ pid: Int32) -> Bool {
        // Check if process exists by sending signal 0
        return kill(pid, 0) == 0
    }

    private func forceKillPID(_ pid: Int32) {
        print("Force killing PID \(pid) with SIGKILL...")
        kill(pid, SIGKILL)
    }

    private func killProcessFromPIDFile() {
        guard let pid = readPIDFromFile() else {
            print("No PID file found")
            return
        }

        if isProcessRunning(pid) {
            print("Found running process with PID \(pid), killing it...")
            forceKillPID(pid)

            // Wait a bit and verify it's dead
            usleep(500_000) // 0.5 seconds
            if isProcessRunning(pid) {
                print("Warning: Process \(pid) still running after SIGKILL")
            } else {
                print("Successfully killed process \(pid)")
            }
        } else {
            print("PID \(pid) is not running")
        }
    }

    private func cleanupStalePID() {
        guard let pid = readPIDFromFile() else { return }

        if isProcessRunning(pid) {
            print("Found stale proxy process (PID: \(pid)), killing it...")
            forceKillPID(pid)
            usleep(500_000) // 0.5 seconds
        }

        removePIDFile()
    }
}

// MARK: - Discovery Response Models

private struct DiscoveryResponse: Codable {
    let network: NetworkInfo
}

private struct NetworkInfo: Codable {
    let local: LocalInfo
    let tailscale: TailscaleInfo?
}

private struct LocalInfo: Codable {
    let url: String
}

private struct TailscaleInfo: Codable {
    let url: String
}
