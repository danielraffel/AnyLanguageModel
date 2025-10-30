import Foundation
import os.log

/// Simple logger for OAuth operations
public struct Logger: Sendable {
    private let category: String
    private let osLog: OSLog

    public init(category: String = "AnyLanguageModel") {
        self.category = category
        self.osLog = OSLog(subsystem: "com.anylanguagemodel.oauth", category: category)
    }

    public func debug(_ message: String) {
        os_log("%{public}@", log: osLog, type: .debug, message)
    }

    public func info(_ message: String) {
        os_log("%{public}@", log: osLog, type: .info, message)
    }

    public func warning(_ message: String) {
        os_log("%{public}@", log: osLog, type: .default, message)
    }

    public func error(_ message: String) {
        os_log("%{public}@", log: osLog, type: .error, message)
    }
}
