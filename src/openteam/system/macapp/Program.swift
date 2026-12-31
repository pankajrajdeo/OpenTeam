import Foundation

/// The running program: what `openteam app install` wrote into Info.plist, and what the app asks of it.
enum Program {
    static let info = Bundle.main.infoDictionary ?? [:]
    static let name = info["CFBundleName"] as? String ?? "OpenTeam"
    static let command = info["OpenTeamCommand"] as? [String] ?? []
    static let environment = info["OpenTeamEnvironment"] as? [String: String] ?? [:]

    /// What a person types to do something with the program.
    static func terminal(_ word: String) -> String {
        let path = command.dropLast(2).last ?? "openteam"      // ... <openteam> open --no-browser
        return "\"\(path)\" \(word)"
    }

    /// Runs one word of the command line program, such as "start". What it says on stderr is meant for the person. -1: it is not there any more.
    static func run(_ words: [String], seconds: Double, _ done: @escaping (Int32, String) -> Void) {
        DispatchQueue.global(qos: .userInitiated).async {
            var code: Int32 = -1
            var said = ""
            if let tool = command.first {
                let process = Process()
                let out = Pipe()
                process.executableURL = URL(fileURLWithPath: tool)
                process.arguments = Array(command.dropFirst().dropLast(2)) + words
                process.environment = ProcessInfo.processInfo.environment.merging(environment) { _, ours in ours }
                process.standardOutput = FileHandle.nullDevice
                process.standardError = out
                if (try? process.run()) != nil {
                    let watch = DispatchWorkItem { process.terminate() }
                    DispatchQueue.global().asyncAfter(deadline: .now() + seconds, execute: watch)
                    said = String(data: out.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
                    process.waitUntilExit()
                    watch.cancel()
                    code = process.terminationStatus
                }
            }
            DispatchQueue.main.async { done(code, said.trimmingCharacters(in: .whitespacesAndNewlines)) }
        }
    }

    /// A one-time sign-in link from the command line program. It is used at once and written nowhere.
    static func link(_ done: @escaping (URL?) -> Void) {
        DispatchQueue.global(qos: .userInitiated).async {
            var found: URL?
            if let tool = command.first {
                let process = Process()
                let out = Pipe()
                process.executableURL = URL(fileURLWithPath: tool)
                process.arguments = Array(command.dropFirst())
                process.environment = ProcessInfo.processInfo.environment.merging(environment) { _, ours in ours }
                process.standardOutput = out
                process.standardError = FileHandle.nullDevice
                if (try? process.run()) != nil {
                    let watch = DispatchWorkItem { process.terminate() }
                    DispatchQueue.global().asyncAfter(deadline: .now() + 30, execute: watch)
                    let said = String(data: out.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
                    process.waitUntilExit()
                    watch.cancel()
                    let first = said.split(separator: "\n").first.map(String.init) ?? ""
                    if process.terminationStatus == 0, first.hasPrefix("http://127.0.0.1:"), first.contains("#code=") {
                        found = URL(string: first)
                    }
                }
            }
            DispatchQueue.main.async { done(found) }
        }
    }

    private static let session: URLSession = {
        let setup = URLSessionConfiguration.ephemeral
        setup.connectionProxyDictionary = [:]                  // never through a proxy
        setup.httpShouldSetCookies = false
        setup.timeoutIntervalForRequest = 8
        return URLSession(configuration: setup)
    }()

    /// GET from our own program, or POST with a body. The status is 0 when it does not answer.
    static func read(_ url: URL, cookie: String? = nil, post: [String: Any]? = nil, done: @escaping (Int, [String: Any]) -> Void) {
        var ask = URLRequest(url: url)
        if let post = post {
            ask.httpMethod = "POST"
            ask.httpBody = try? JSONSerialization.data(withJSONObject: post)
            ask.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        if let cookie = cookie { ask.setValue("openteam=\(cookie)", forHTTPHeaderField: "Cookie") }
        session.dataTask(with: ask) { data, reply, _ in
            let found = data.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]
            DispatchQueue.main.async { done((reply as? HTTPURLResponse)?.statusCode ?? 0, found ?? [:]) }
        }.resume()
    }
}
