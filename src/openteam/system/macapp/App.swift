import Cocoa

/// Start, the menus and quitting.
final class AppDelegate: NSObject, NSApplicationDelegate {
    private var page: PageWindow!
    private var status: Status!
    private var awake: NSObjectProtocol?

    func applicationDidFinishLaunching(_ note: Notification) {
        // Without this macOS may let the app sleep, and notices come late.
        awake = ProcessInfo.processInfo.beginActivity(options: .userInitiatedAllowingIdleSystemSleep, reason: "Notices")
        page = PageWindow()
        status = Status(page)
        NSApp.mainMenu = menus()
        page.signIn()
        if !CommandLine.arguments.contains("--background") { page.show() }
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows: Bool) -> Bool {
        page.show()
        return false
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }

    // The sign-in of this window does not stay on disk; the next start asks for a new one.
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        let store = page.web.configuration.websiteDataStore.httpCookieStore
        store.getAllCookies { cookies in
            let left = DispatchGroup()
            for cookie in cookies where cookie.name == "openteam" {
                left.enter()
                store.delete(cookie) { left.leave() }
            }
            left.notify(queue: .main) { sender.reply(toApplicationShouldTerminate: true) }
        }
        return .terminateLater
    }

    @objc private func newConversation() { page.go("new") }
    @objc private func settings() { page.go("settings") }
    @objc private func reload() { page.reload() }
    @objc private func larger() { page.zoom += 0.1 }
    @objc private func smaller() { page.zoom -= 0.1 }
    @objc private func actualSize() { page.zoom = 1 }

    private func menus() -> NSMenu {
        let bar = NSMenu()
        func menu(_ title: String, _ items: [NSMenuItem]) {
            let holder = NSMenuItem()
            holder.submenu = NSMenu(title: title)
            items.forEach { holder.submenu!.addItem($0) }
            bar.addItem(holder)
        }
        // Without a target the action goes to whatever has the focus, such as a text field.
        func item(_ title: String, _ action: Selector, _ key: String = "", mine: Bool = false) -> NSMenuItem {
            let made = NSMenuItem(title: title, action: action, keyEquivalent: key)
            if mine { made.target = self }
            return made
        }
        let again = item("Redo", Selector(("redo:")), "z")
        again.keyEquivalentModifierMask = [.command, .shift]
        let plus = item("Larger", #selector(larger), "=", mine: true)     // the same key without Shift
        plus.isHidden = true
        plus.allowsKeyEquivalentWhenHidden = true

        menu(Program.name, [item("Settings…", #selector(settings), ",", mine: true), .separator(),
                            item("Hide \(Program.name)", #selector(NSApplication.hide(_:)), "h"), .separator(),
                            item("Quit \(Program.name)", #selector(NSApplication.terminate(_:)), "q")])
        menu("File", [item("New conversation", #selector(newConversation), "n", mine: true),
                      item("Close window", #selector(NSWindow.performClose(_:)), "w")])
        menu("Edit", [item("Undo", Selector(("undo:")), "z"), again, .separator(),
                      item("Cut", #selector(NSText.cut(_:)), "x"), item("Copy", #selector(NSText.copy(_:)), "c"),
                      item("Paste", #selector(NSText.paste(_:)), "v"), item("Select all", #selector(NSText.selectAll(_:)), "a")])
        menu("View", [item("Reload", #selector(reload), "r", mine: true), .separator(),
                      item("Actual size", #selector(actualSize), "0", mine: true),
                      item("Larger", #selector(larger), "+", mine: true), plus,
                      item("Smaller", #selector(smaller), "-", mine: true)])
        menu("Window", [item("Minimise", #selector(NSWindow.performMiniaturize(_:)), "m"),
                        item("Zoom", #selector(NSWindow.performZoom(_:)))])
        return bar
    }
}
