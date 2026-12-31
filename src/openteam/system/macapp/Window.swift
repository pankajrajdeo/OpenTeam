import Cocoa
import WebKit

/// The window with the page. Only addresses of our own program load in it.
final class PageWindow: NSObject, NSWindowDelegate, WKScriptMessageHandler {
    let window: NSWindow
    let web: WKWebView
    var origin: URL?                       // of the program, as the last sign-in link said
    private(set) var down = false          // the page that says the program does not answer is shown
    private var signing = false
    private var signed = Date.distantPast
    private var loads = 0
    private var wanted: String?            // where to go once signed in
    var others: [NSWindow] = []            // files that the page opens beside itself
    var given: Set<String> = []            // names of downloads that may not be written yet

    /// The page tells when it shows "Not signed in". It can say nothing else.
    private static let watcher = """
    const gate = document.getElementById('gate');
    if (gate) {
      const look = () => { if (!gate.hidden) webkit.messageHandlers.signedOut.postMessage(null); };
      new MutationObserver(look).observe(gate, { attributes: true });
      look();
    }
    """

    override init() {
        let setup = WKWebViewConfiguration()
        setup.applicationNameForUserAgent = "OpenTeamApp"
        setup.userContentController.addUserScript(WKUserScript(source: Self.watcher, injectionTime: .atDocumentEnd, forMainFrameOnly: true))
        web = WKWebView(frame: .zero, configuration: setup)
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1200, height: 800),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        super.init()
        setup.userContentController.add(self, name: "signedOut")
        web.navigationDelegate = self
        web.uiDelegate = self
        web.allowsBackForwardNavigationGestures = true
        web.pageZoom = zoom
        window.title = Program.name
        window.minSize = NSSize(width: 360, height: 400)
        window.isReleasedWhenClosed = false
        window.contentView = web
        window.delegate = self
        window.center()
        window.setFrameAutosaveName("main")
    }

    func show() {
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {      // the red button hides
        sender.orderOut(nil)
        return false
    }

    var zoom: CGFloat {
        get { CGFloat(UserDefaults.standard.object(forKey: "zoom") as? Double ?? 1) }
        set {
            let size = min(2, max(0.6, newValue))
            UserDefaults.standard.set(Double(size), forKey: "zoom")
            web.pageZoom = size
        }
    }

    // MARK: signing in

    func signIn() {
        if signing { return }
        signing = true
        Program.link { link in
            guard let link = link else { return self.fail() }
            self.origin = URL(string: "/", relativeTo: link)?.absoluteURL
            Program.read(URL(string: "/health", relativeTo: link)!) { status, _ in
                if status == 200 { self.load(link) } else { self.fail() }
            }
        }
    }

    private func load(_ link: URL) {
        loads += 1
        var parts = URLComponents(url: link, resolvingAgainstBaseURL: false)!
        parts.query = "app=\(loads)"       // a new address, so that the page starts again and reads the code
        let place = wanted ?? (down ? nil : web.url?.fragment)
        if let place = place, !place.isEmpty, !place.hasPrefix("code=") { parts.percentEncodedFragment! += "&" + place }
        wanted = nil
        down = false
        signing = false
        signed = Date()
        web.load(URLRequest(url: parts.url!))
    }

    /// A conversation, "new", "settings" or "work".
    func go(_ place: String) {
        show()
        if down || signing || web.url == nil {
            wanted = place
            if down { signIn() }
        } else {
            web.evaluateJavaScript("location.hash = '\(place)'", completionHandler: nil)
        }
    }

    func reload() {
        if down || web.url == nil { signIn() } else { web.reload() }
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, !down else { return }
        // Signed out again right after a sign-in: say so, do not go round and round.
        if Date().timeIntervalSince(signed) < 10 { fail() } else { signIn() }
    }

    /// The button "Start OpenTeam" of the page below.
    func start() {
        if signing { return }
        signing = true
        say("OpenTeam is starting", "<p>This takes up to half a minute.</p>")
        Program.run(["start"], seconds: 120) { code, said in
            self.signing = false
            if code == 0 { return self.signIn() }
            let why = said.hasPrefix("openteam: ") ? String(said.dropFirst(10)) : said
            self.fail(code == -1 ? "Its files are not on this computer any more." : why.isEmpty ? "It could not be started." : String(why.suffix(600)), again: code == -1)
        }
    }

    /// What stands in place of the page while the program does not answer. `gone`: only setting it up again helps.
    func fail(_ why: String? = nil, again gone: Bool = false) {
        signing = false
        down = true
        let act = gone ? "<a class=\"main\" href=\"https://github.com/pankajrajdeo/OpenTeam#install\">How to set it up again</a>" : "<a class=\"main\" href=\"openteam:start\">Start OpenTeam</a>"
        say(why == nil ? "OpenTeam is not running" : "OpenTeam did not start",
            "<p>\(plain(why ?? "The part that does the work was stopped, or this computer has just started. Your conversations are saved."))</p><p>\(act) <a href=\"openteam:retry\">Check again</a></p>"
            + (why == nil || gone ? "" : "<details><summary>For somebody who helps you</summary><p>This command in Terminal says more:</p><code>\(plain(Program.terminal("doctor")))</code></details>"))
    }

    private func plain(_ words: String) -> String {
        words.replacingOccurrences(of: "&", with: "&amp;").replacingOccurrences(of: "<", with: "&lt;").replacingOccurrences(of: ">", with: "&gt;")
    }

    private func say(_ title: String, _ content: String) {
        down = true
        web.loadHTMLString("""
        <!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><meta name="color-scheme" content="light dark"><title>OpenTeam</title>
        <style>:root{color-scheme:light dark}body{font:15px/1.5 -apple-system,sans-serif;max-width:36em;margin:15vh auto;padding:0 24px}h1{font-size:24px;font-weight:600;line-height:1.3}
        p a{display:inline-block;margin:4px 8px 4px 0;padding:7px 16px;border:1px solid #8888;border-radius:9px;text-decoration:none;color:inherit}
        p a.main{border-color:CanvasText;background:CanvasText;color:Canvas}a:focus-visible,summary:focus-visible{outline:2px solid Highlight;outline-offset:2px}
        details{margin-top:24px}code{display:block;padding:8px 12px;border:1px solid #8886;border-radius:6px;overflow-wrap:anywhere}</style>
        <h1>\(title)</h1>\(content)</html>
        """, baseURL: nil)
    }

    func ours(_ url: URL) -> Bool {
        url.scheme == "http" && ["127.0.0.1", "localhost"].contains(url.host ?? "") && url.port != nil && url.port == origin?.port
    }

    /// Another address goes to the ordinary browser, and nothing but the web and mail.
    func outside(_ url: URL) {
        if ["http", "https", "mailto"].contains(url.scheme?.lowercased() ?? "") { NSWorkspace.shared.open(url) }
    }
}
