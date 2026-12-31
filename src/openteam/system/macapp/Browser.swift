import Cocoa
import WebKit

/// What a bare WKWebView does not do and the page needs: where an address goes, downloads, dialogs,
/// the file chooser, a second window and the microphone.
extension PageWindow: WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
    func webView(_ view: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = action.request.url else { return decisionHandler(.cancel) }
        let main = action.targetFrame?.isMainFrame ?? true
        if down && url.absoluteString == "openteam:retry" {
            signIn()
        } else if down && url.absoluteString == "openteam:start" {
            start()
        } else if ours(url) || url.scheme == "blob" {
            return decisionHandler(action.shouldPerformDownload ? .download : .allow)
        } else if url.scheme == "about" || (url.scheme == "data" && !main) {
            return decisionHandler(.allow)
        } else if action.navigationType == .linkActivated && action.sourceFrame.isMainFrame {
            // A preview inside the page may have been written by an agent, and its script can click a link of its own.
            // A file in a window of its own may do that too, so there the person sees the whole address first.
            if view === web || agreed(url) { outside(url) }
        }
        decisionHandler(.cancel)
    }

    func webView(_ view: WKWebView, decidePolicyFor found: WKNavigationResponse, decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        let how = (found.response as? HTTPURLResponse)?.value(forHTTPHeaderField: "Content-Disposition") ?? ""
        decisionHandler(how.hasPrefix("attachment") || !found.canShowMIMEType ? .download : .allow)
    }

    func webView(_ view: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        let e = error as NSError
        // 102: the load became a download. Cancelled: another load took its place.
        if view === web && !(e.domain == "WebKitErrorDomain" && e.code == 102) && e.code != NSURLErrorCancelled { fail() }
    }

    func webViewWebContentProcessDidTerminate(_ view: WKWebView) {
        if view === web { signIn() }
    }

    // MARK: downloads

    func webView(_ view: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
        download.delegate = self
    }

    func webView(_ view: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) {
        download.delegate = self
    }

    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse, suggestedFilename: String,
                  completionHandler: @escaping (URL?) -> Void) {
        let folder = (Program.info["OpenTeamDownloads"] as? String).map { URL(fileURLWithPath: $0) }
            ?? FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask)[0]
        let file = Self.free(suggestedFilename, in: folder, taken: given)
        given.insert(file.path)
        completionHandler(file)
    }

    /// A name that nothing has yet: "notes.csv", "notes 2.csv", ...
    static func free(_ name: String, in folder: URL, taken: Set<String>) -> URL {
        var plain = (name as NSString).lastPathComponent
        while plain.hasPrefix(".") { plain.removeFirst() }
        if plain.isEmpty || plain == "/" { plain = "download" }
        let stem = (plain as NSString).deletingPathExtension, kind = (plain as NSString).pathExtension
        var url = folder.appendingPathComponent(plain)
        var n = 1
        while taken.contains(url.path) || FileManager.default.fileExists(atPath: url.path) {
            n += 1
            url = folder.appendingPathComponent(kind.isEmpty ? "\(stem) \(n)" : "\(stem) \(n).\(kind)")
        }
        return url
    }

    func downloadDidFinish(_ download: WKDownload) {
        NSApp.requestUserAttention(.informationalRequest)
    }

    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        tell("The file could not be saved.", error.localizedDescription)
    }

    // MARK: windows, dialogs, files, microphone

    func webView(_ view: WKWebView, createWebViewWith setup: WKWebViewConfiguration, for action: WKNavigationAction,
                 windowFeatures: WKWindowFeatures) -> WKWebView? {
        guard let url = action.request.url else { return nil }
        if !ours(url) && url.scheme != "blob" {
            if action.sourceFrame.isMainFrame && (view === web || agreed(url)) { outside(url) }
            return nil
        }
        // A file of our own, such as "Open in a new tab": a second window, which the browser could not open.
        let second = WKWebView(frame: .zero, configuration: setup)
        second.navigationDelegate = self
        second.uiDelegate = self
        let holder = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 800, height: 700),
                              styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        holder.isReleasedWhenClosed = false
        holder.title = Program.name
        holder.contentView = second
        holder.center()
        holder.makeKeyAndOrderFront(nil)
        others = others.filter { $0.isVisible || $0.isMiniaturized } + [holder]
        return second
    }

    func webViewDidClose(_ view: WKWebView) {
        if view !== web { view.window?.close() }
    }

    private func agreed(_ url: URL) -> Bool {
        let alert = NSAlert()
        alert.messageText = "This file wants to open an address in your browser."
        alert.informativeText = String(url.absoluteString.prefix(600))
        alert.addButton(withTitle: "Cancel")
        alert.addButton(withTitle: "Open")
        return alert.runModal() == .alertSecondButtonReturn
    }

    private func tell(_ title: String, _ words: String) {
        let alert = NSAlert()
        alert.messageText = title
        alert.informativeText = words
        alert.runModal()
    }

    func webView(_ view: WKWebView, runJavaScriptAlertPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping () -> Void) {
        tell(Program.name, message)
        completionHandler()
    }

    func webView(_ view: WKWebView, runJavaScriptConfirmPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping (Bool) -> Void) {
        let alert = NSAlert()
        alert.messageText = message
        alert.addButton(withTitle: "Continue")
        alert.addButton(withTitle: "Cancel")
        completionHandler(alert.runModal() == .alertFirstButtonReturn)
    }

    func webView(_ view: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping ([URL]?) -> Void) {
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.canChooseDirectories = parameters.allowsDirectories
        panel.begin { completionHandler($0 == .OK ? panel.urls : nil) }
    }

    func webView(_ view: WKWebView, requestMediaCapturePermissionFor who: WKSecurityOrigin, initiatedByFrame frame: WKFrameInfo,
                 type: WKMediaCaptureType, decisionHandler: @escaping (WKPermissionDecision) -> Void) {
        let us = who.protocol == "http" && who.host == origin?.host && who.port == origin?.port
        decisionHandler(us && type == .microphone ? .grant : .deny)
    }
}
