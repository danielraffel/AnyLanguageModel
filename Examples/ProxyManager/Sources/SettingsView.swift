import SwiftUI

struct SettingsView: View {
    @ObservedObject var settings = ProxySettings.shared
    @Environment(\.dismiss) private var dismiss
    @State private var showRestartWarning = false

    var body: some View {
        VStack(alignment: .leading, spacing: 20) {
            // Port Configuration
            GroupBox(label: Label("Server Port", systemImage: "network")) {
                VStack(alignment: .leading, spacing: 12) {
                    HStack {
                        Text("Port:")
                            .frame(width: 80, alignment: .leading)
                        TextField("3000", value: $settings.port, format: .number.grouping(.never))
                            .textFieldStyle(.roundedBorder)
                            .frame(width: 80)
                        Text("(current: \(settings.port.formatted(.number.grouping(.never))))")
                            .foregroundColor(.secondary)
                            .font(.callout)
                    }

                    Text("⚠️ After changing the port, you must stop and restart the proxy for it to take effect.")
                        .font(.caption)
                        .foregroundColor(.orange)
                        .padding(.leading, 80)
                }
                .padding(8)
            }

            // Auto-start
            GroupBox(label: Label("Startup", systemImage: "power")) {
                Toggle(isOn: $settings.autoStart) {
                    VStack(alignment: .leading, spacing: 4) {
                        Text("Start proxy automatically when app launches")
                        Text("Proxy will start as soon as ProxyManager opens")
                            .font(.caption)
                            .foregroundColor(.secondary)
                    }
                }
                .padding(8)
            }

            // Paths Info
            GroupBox(label: Label("File Locations", systemImage: "folder")) {
                VStack(alignment: .leading, spacing: 8) {
                    InfoRow(title: "Proxy Files", value: "Examples/ProxyManager/proxy/")
                    InfoRow(title: "Log File", value: "~/.proxy-manager/logs/proxy.log")
                    InfoRow(title: "PID File", value: "~/.proxy-manager/proxy.pid")
                }
                .padding(8)
            }

            Spacer()

            // Action Buttons
            HStack(spacing: 12) {
                Button("Reset to Defaults") {
                    settings.reset()
                }
                .buttonStyle(.bordered)
                .help("Reset port to 3000 and disable auto-start")

                Spacer()

                Button("Done") {
                    dismiss()
                }
                .buttonStyle(.borderedProminent)
                .keyboardShortcut(.defaultAction)
            }
        }
        .padding(24)
        .frame(width: 550, height: 450)
    }
}

struct InfoRow: View {
    let title: String
    let value: String

    var body: some View {
        HStack(alignment: .top, spacing: 8) {
            Text(title + ":")
                .frame(width: 100, alignment: .leading)
                .foregroundColor(.secondary)
            Text(value)
                .font(.system(.body, design: .monospaced))
                .textSelection(.enabled)
        }
        .font(.callout)
    }
}

#Preview {
    SettingsView()
}
