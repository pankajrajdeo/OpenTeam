import Cocoa
import UserNotifications
import WebKit

/// The menu bar item, the number in the Dock and the notices. It reads what the page may read, with
/// the sign-in of the window, also while the window is closed.
final class Status: NSObject, UNUserNotificationCenterDelegate {
    private let page: PageWindow
    private let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    private let waiting = NSMenuItem()
    private let working = NSMenuItem()
    private let pausing = NSMenuItem()
    private var pausedSince: Double?
    private let login = NSMenuItem()
    private var told = Int(Date().timeIntervalSince1970 * 1000)     // a notice from before the start is not news
    private var plain = false                                       // macOS takes no notices from this app

    init(_ page: PageWindow) {
        self.page = page
        super.init()
        item.button?.image = Self.mark()
        item.button?.imagePosition = .imageLeading
        let menu = NSMenu()
        menu.autoenablesItems = false
        func add(_ entry: NSMenuItem, _ title: String, _ action: Selector) {
            entry.title = title
            entry.action = action
            entry.target = self
            menu.addItem(entry)
        }
        add(waiting, "Waits for you", #selector(openWork))
        add(working, "At work", #selector(openWork))
        menu.addItem(.separator())
        add(pausing, "Pause everything", #selector(turnPause))
        add(NSMenuItem(), "Open \(Program.name)", #selector(open))
        add(login, "Open at login", #selector(turnLogin))
        menu.addItem(.separator())
        add(NSMenuItem(), "Quit", #selector(quit))
        item.menu = menu
        login.state = FileManager.default.fileExists(atPath: loginFile.path) ? .on : .off
        show(nil, nil)

        let center = UNUserNotificationCenter.current()
        center.delegate = self
        center.requestAuthorization(options: [.alert, .sound, .badge]) { _, error in
            if error != nil { DispatchQueue.main.async { self.plain = true } }
        }
        Timer.scheduledTimer(withTimeInterval: 5, repeats: true) { _ in self.look() }
    }

    /// The mark in one colour, which macOS turns light or dark: an O of two halves, one of them paler.
    static func mark() -> NSImage {
        let mark = NSImage(size: NSSize(width: 17, height: 17), flipped: true) { _ in
            let left = half([(9.8, 3.4), (3.4, 3.4), (3.4, 13.6), (8, 13.6)])
            let right = half([(7.2, 13.6), (13.6, 13.6), (13.6, 3.4), (9.8, 3.4)])
            let pale = NSColor.black.withAlphaComponent(0.5)
            pale.setStroke()
            right.stroke()
            NSColor.black.setStroke()
            left.stroke()
            pale.setStroke()        // the pale half ends over the other one
            NSGraphicsContext.current?.compositingOperation = .copy
            half([(7.2, 13.6), (9.4, 13.6)]).stroke()
            return true
        }
        mark.isTemplate = true
        mark.accessibilityDescription = Program.name
        return mark
    }

    private static func half(_ points: [(Double, Double)]) -> NSBezierPath {
        let path = NSBezierPath()
        let all = points.map { NSPoint(x: $0.0, y: $0.1) }
        path.move(to: all[0])
        for (corner, next) in zip(all.dropFirst(), all.dropFirst(2)) { path.appendArc(from: corner, to: next, radius: 4.3) }
        path.line(to: all[all.count - 1])
        path.lineWidth = 3.8
        path.lineCapStyle = .round
        return path
    }

    @objc private func open() { page.show() }
    @objc private func openWork() { page.go("work") }
    @objc private func quit() { NSApp.terminate(nil) }

    private func show(_ waits: Int?, _ works: Int?) {
        waiting.title = waits.map { "Waits for you (\($0))" } ?? "OpenTeam is not running"
        waiting.isEnabled = waits != nil
        working.title = "At work (\(works ?? 0))"
        working.isHidden = works == nil
        let n = waits ?? 0
        item.button?.title = n > 0 ? " \(n)" : ""
        NSApp.dockTile.badgeLabel = n > 0 ? String(n) : nil
        pausing.isHidden = waits == nil
    }

    private func paused(_ since: Double?) {
        pausedSince = since
        let time = DateFormatter()
        time.timeStyle = .short
        pausing.title = since.map { "Go on (paused since \(time.string(from: Date(timeIntervalSince1970: $0))))" } ?? "Pause everything"
    }

    @objc private func turnPause() { pause(pausedSince == nil) }

    /// Reads whether everything is paused; with `on`, pauses or lets it go on first.
    private func pause(_ on: Bool? = nil) {
        guard let origin = page.origin else { return }
        page.web.configuration.websiteDataStore.httpCookieStore.getAllCookies { cookies in
            guard let cookie = cookies.first(where: { $0.name == "openteam" && $0.domain == origin.host })?.value else { return }
            Program.read(origin.appendingPathComponent("api/pause"), cookie: cookie, post: on.map { ["on": $0] }) { status, found in
                if status == 200 { self.paused(found["since"] as? Double) }
            }
        }
    }

    private func look() {
        // Removed with `openteam app remove` while it runs: it goes.
        if !FileManager.default.fileExists(atPath: Bundle.main.executablePath ?? "") { return NSApp.terminate(nil) }
        guard let origin = page.origin else { return }
        if page.down {
            show(nil, nil)
            Program.read(origin.appendingPathComponent("health")) { status, _ in
                if status == 200 && self.page.down { self.page.signIn() }
            }
            return
        }
        page.web.configuration.websiteDataStore.httpCookieStore.getAllCookies { cookies in
            guard let cookie = cookies.first(where: { $0.name == "openteam" && $0.domain == origin.host })?.value else { return }
            Program.read(origin.appendingPathComponent("api/at-work"), cookie: cookie) { status, found in
                if status == 401 { return self.page.signIn() }
                // Counted by the server, so that it is the number of the list on the page.
                guard status == 200, let waits = found["waits"] as? Int, let works = found["works"] as? Int else { return self.show(nil, nil) }
                self.show(waits, works)
            }
            self.pause()
            Program.read(origin.appendingPathComponent("api/notice"), cookie: cookie) { status, found in
                if status == 200 { self.notice(found) }
            }
        }
    }

    private func notice(_ found: [String: Any]) {
        guard let id = found["id"] as? Int, id > told,
              let title = found["title"] as? String, let body = found["body"] as? String else { return }
        told = id
        if NSApp.isActive && page.window.isKeyWindow { return }      // the person is looking already
        if plain {                                                   // shown, but a click cannot open the conversation
            let script = Process()
            script.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
            script.arguments = ["-e", "on run a", "-e", "display notification (item 1 of a) with title (item 2 of a)", "-e", "end run", body, title]
            try? script.run()
            return
        }
        let content = UNMutableNotificationContent()
        content.title = title
        content.body = body
        content.sound = .default
        content.userInfo = ["room": found["room"] as? String ?? ""]
        UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: String(id), content: content, trigger: nil))
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notice: UNNotification,
                                withCompletionHandler done: @escaping (UNNotificationPresentationOptions) -> Void) {
        done([.banner, .sound])
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse,
                                withCompletionHandler done: @escaping () -> Void) {
        let room = response.notification.request.content.userInfo["room"] as? String ?? ""
        DispatchQueue.main.async {
            if room.range(of: "^[A-Za-z0-9_-]+$", options: .regularExpression) != nil { self.page.go("room=\(room)") } else { self.page.show() }
            done()
        }
    }

    // MARK: open at login

    private var loginName: String { "\(Bundle.main.bundleIdentifier ?? "com.openteam.app").login" }
    private var loginFile: URL { URL(fileURLWithPath: NSHomeDirectory()).appendingPathComponent("Library/LaunchAgents/\(loginName).plist") }

    /// A small launchd file that opens the app without its window. It counts from the next login.
    @objc private func turnLogin() {
        if login.state == .on {
            try? FileManager.default.removeItem(at: loginFile)
        } else {
            let job: [String: Any] = ["Label": loginName, "RunAtLoad": true,
                                      "ProgramArguments": ["/usr/bin/open", "-g", Bundle.main.bundlePath, "--args", "--background"]]
            try? FileManager.default.createDirectory(at: loginFile.deletingLastPathComponent(), withIntermediateDirectories: true)
            try? PropertyListSerialization.data(fromPropertyList: job, format: .xml, options: 0).write(to: loginFile)
        }
        login.state = FileManager.default.fileExists(atPath: loginFile.path) ? .on : .off
    }
}
