import SwiftUI
import AppKit

class MenuBarController: NSObject {
    private var statusItem: NSStatusItem!
    private var menu: NSMenu!

    var proxyProcess: ProxyProcess!
    private var connectionMonitor: ConnectionMonitor!

    private var localURLItem: NSMenuItem!
    private var tailscaleURLItem: NSMenuItem!
    private var connectedAppsSubmenu: NSMenu!
    private var startStopItem: NSMenuItem!

    override init() {
        super.init()

        // Initialize components
        proxyProcess = ProxyProcess()
        connectionMonitor = ConnectionMonitor()

        // Set up observers
        proxyProcess.onStatusChange = { [weak self] status in
            DispatchQueue.main.async {
                self?.updateMenuForStatus(status)
            }
        }

        proxyProcess.onURLsDiscovered = { [weak self] urls in
            DispatchQueue.main.async {
                self?.updateURLItems(urls)
            }
        }

        connectionMonitor.onConnectionsUpdate = { [weak self] apps in
            DispatchQueue.main.async {
                self?.updateConnectedApps(apps)
            }
        }

        // Create status bar item
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        if let button = statusItem.button {
            button.image = NSImage(systemSymbolName: "circle.fill", accessibilityDescription: "Proxy Status")
            button.image?.isTemplate = true
        }

        // Create menu
        setupMenu()

        // Start proxy automatically
        proxyProcess.start()
    }

    private func setupMenu() {
        menu = NSMenu()

        // Title
        let titleItem = NSMenuItem(title: "AI Gateway Proxy", action: nil, keyEquivalent: "")
        titleItem.isEnabled = false
        menu.addItem(titleItem)

        menu.addItem(NSMenuItem.separator())

        // URLs section
        localURLItem = NSMenuItem(title: "Local: Loading...", action: #selector(copyURL(_:)), keyEquivalent: "")
        localURLItem.target = self
        menu.addItem(localURLItem)

        tailscaleURLItem = NSMenuItem(title: "Tailscale: Not detected", action: #selector(copyURL(_:)), keyEquivalent: "")
        tailscaleURLItem.target = self
        tailscaleURLItem.isEnabled = false
        menu.addItem(tailscaleURLItem)

        menu.addItem(NSMenuItem.separator())

        // Connected Apps section
        let connectedAppsItem = NSMenuItem(title: "Connected Apps", action: nil, keyEquivalent: "")
        connectedAppsItem.isEnabled = false
        menu.addItem(connectedAppsItem)

        connectedAppsSubmenu = NSMenu()
        let appsMenuItem = NSMenuItem(title: "None", action: nil, keyEquivalent: "")
        appsMenuItem.submenu = connectedAppsSubmenu
        menu.addItem(appsMenuItem)

        menu.addItem(NSMenuItem.separator())

        // Actions
        startStopItem = NSMenuItem(title: "Start Proxy", action: #selector(toggleProxy), keyEquivalent: "s")
        startStopItem.target = self
        menu.addItem(startStopItem)

        let restartItem = NSMenuItem(title: "Restart Proxy", action: #selector(restartProxy), keyEquivalent: "r")
        restartItem.target = self
        menu.addItem(restartItem)

        menu.addItem(NSMenuItem.separator())

        // Settings & Logs
        let logsItem = NSMenuItem(title: "View Logs...", action: #selector(showLogs), keyEquivalent: "l")
        logsItem.target = self
        menu.addItem(logsItem)

        let settingsItem = NSMenuItem(title: "Settings...", action: #selector(showSettings), keyEquivalent: ",")
        settingsItem.target = self
        menu.addItem(settingsItem)

        menu.addItem(NSMenuItem.separator())

        // Quit
        let quitItem = NSMenuItem(title: "Quit", action: #selector(quit), keyEquivalent: "q")
        quitItem.target = self
        menu.addItem(quitItem)

        statusItem.menu = menu
    }

    private func updateMenuForStatus(_ status: ProxyStatus) {
        // Update status icon
        if let button = statusItem.button {
            switch status {
            case .running:
                button.image = NSImage(systemSymbolName: "circle.fill", accessibilityDescription: "Running")
                button.image?.isTemplate = true
                if #available(macOS 14.0, *) {
                    button.image = button.image?.withSymbolConfiguration(
                        NSImage.SymbolConfiguration(paletteColors: [.systemGreen])
                    )
                }
            case .stopped:
                button.image = NSImage(systemSymbolName: "circle", accessibilityDescription: "Stopped")
                button.image?.isTemplate = true
            case .error:
                button.image = NSImage(systemSymbolName: "exclamationmark.circle.fill", accessibilityDescription: "Error")
                button.image?.isTemplate = true
                if #available(macOS 14.0, *) {
                    button.image = button.image?.withSymbolConfiguration(
                        NSImage.SymbolConfiguration(paletteColors: [.systemRed])
                    )
                }
            }
        }

        // Update start/stop button
        switch status {
        case .running:
            startStopItem.title = "Stop Proxy"
            // Start monitoring connections
            connectionMonitor.startMonitoring()
        case .stopped, .error:
            startStopItem.title = "Start Proxy"
            connectionMonitor.stopMonitoring()
            updateConnectedApps([]) // Clear apps
        }
    }

    private func updateURLItems(_ urls: ProxyURLs) {
        localURLItem.title = "Local: \(urls.local)"
        localURLItem.isEnabled = true
        localURLItem.representedObject = urls.local

        if let tailscale = urls.tailscale {
            tailscaleURLItem.title = "Tailscale: \(tailscale)"
            tailscaleURLItem.isEnabled = true
            tailscaleURLItem.representedObject = tailscale
        } else {
            tailscaleURLItem.title = "Tailscale: Not detected"
            tailscaleURLItem.isEnabled = false
            tailscaleURLItem.representedObject = nil
        }
    }

    private func updateConnectedApps(_ apps: [ConnectedApp]) {
        connectedAppsSubmenu.removeAllItems()

        if apps.isEmpty {
            let noneItem = NSMenuItem(title: "None", action: nil, keyEquivalent: "")
            noneItem.isEnabled = false
            connectedAppsSubmenu.addItem(noneItem)
        } else {
            for app in apps {
                let appItem = NSMenuItem(title: app.displayName, action: nil, keyEquivalent: "")
                appItem.isEnabled = false
                connectedAppsSubmenu.addItem(appItem)

                // Add details as indented sub-items
                if !app.provider.isEmpty {
                    let providerItem = NSMenuItem(title: "  Provider: \(app.provider)", action: nil, keyEquivalent: "")
                    providerItem.isEnabled = false
                    providerItem.indentationLevel = 1
                    connectedAppsSubmenu.addItem(providerItem)
                }

                if !app.model.isEmpty {
                    let modelItem = NSMenuItem(title: "  Model: \(app.model)", action: nil, keyEquivalent: "")
                    modelItem.isEnabled = false
                    modelItem.indentationLevel = 1
                    connectedAppsSubmenu.addItem(modelItem)
                }

                // Add separator between apps
                if app.id != apps.last?.id {
                    connectedAppsSubmenu.addItem(NSMenuItem.separator())
                }
            }
        }
    }

    // MARK: - Actions

    @objc private func copyURL(_ sender: NSMenuItem) {
        guard let url = sender.representedObject as? String else { return }

        let pasteboard = NSPasteboard.general
        pasteboard.clearContents()
        pasteboard.setString(url, forType: .string)

        // Show brief notification
        if let button = statusItem.button {
            let originalTitle = button.title
            button.title = "✓ Copied"
            DispatchQueue.main.asyncAfter(deadline: .now() + 1.0) {
                button.title = originalTitle
            }
        }
    }

    @objc private func toggleProxy() {
        switch proxyProcess.status {
        case .running:
            proxyProcess.stop()
        case .stopped, .error:
            proxyProcess.start()
        }
    }

    @objc private func restartProxy() {
        proxyProcess.restart()
    }

    @objc private func showLogs() {
        // Open logs in Console app or a simple window
        let logPath = proxyProcess.logFilePath
        NSWorkspace.shared.open(URL(fileURLWithPath: logPath))
    }

    @objc private func showSettings() {
        // For now, open the proxy directory
        let proxyPath = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("ai-gateway/proxy")
        NSWorkspace.shared.open(proxyPath)
    }

    @objc private func quit() {
        NSApplication.shared.terminate(nil)
    }
}
