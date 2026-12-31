import Cocoa

let app = NSApplication.shared

// A second start shows the window of the first.
let twins = NSRunningApplication.runningApplications(withBundleIdentifier: Bundle.main.bundleIdentifier ?? "-")
    .filter { $0.processIdentifier != ProcessInfo.processInfo.processIdentifier }
if let first = twins.first?.bundleURL {
    NSWorkspace.shared.openApplication(at: first, configuration: NSWorkspace.OpenConfiguration()) { _, _ in exit(0) }
    RunLoop.main.run()
}

let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
