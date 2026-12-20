import AppKit
import CryptoKit
import Foundation
import Security

private let releases = "https://github.com/HTY679/codex-context-panel/releases/"
private let maxSize = 64 * 1024 * 1024
private let files = FileManager.default
private enum Failure: Error { case invalid, download, install, disabled, busy }

private struct Version: Comparable {
    let parts: [Int]
    var text: String { parts.map(String.init).joined(separator: ".") }
    init(_ value: String) throws {
        parts = value.split(separator: ".", omittingEmptySubsequences: false).compactMap { Int($0) }
        guard parts.count == 3, parts.allSatisfy({ (0...99999).contains($0) }), text == value else {
            throw Failure.invalid
        }
    }
    static func < (a: Self, b: Self) -> Bool { a.parts.lexicographicallyPrecedes(b.parts) }
}

private struct Release {
    let version: Version
    let size: Int
    let digest: String
    var url: URL {
        URL(string: releases+"download/v"+version.text+"/Codex-Context-Panel-macOS-arm64.zip")!
    }

    init(_ bytes: Data) throws {
        guard bytes.count <= 4096, let text = String(data: bytes, encoding: .ascii) else {throw Failure.invalid}
        let lines = text.components(separatedBy: "\n")
        guard lines.count == 6, lines[0] == "codex-context-panel-v1", lines[5].isEmpty,
              let signature = Data(base64Encoded: lines[4]), signature.count == 384,
              let keyData = Data(base64Encoded: releasePublicKey),
              let key = SecKeyCreateWithData(keyData as CFData, [
                kSecAttrKeyType: kSecAttrKeyTypeRSA,
                kSecAttrKeyClass: kSecAttrKeyClassPublic
              ] as CFDictionary, nil) else {throw Failure.invalid}
        let signed = Data((lines.prefix(4).joined(separator: "\n")+"\n").utf8)
        guard SecKeyVerifySignature(key, .rsaSignatureMessagePKCS1v15SHA256,
                                    signed as CFData, signature as CFData, nil) else {throw Failure.invalid}
        version = try Version(lines[1])
        func asset(_ line: String) throws -> (Int, String) {
            let pair = line.components(separatedBy: " ")
            guard pair.count == 2, let n = Int(pair[0]), String(n) == pair[0],
                  (1...maxSize).contains(n), pair[1].count == 64,
                  pair[1].allSatisfy({ "0123456789abcdef".contains($0) }) else {throw Failure.invalid}
            return (n,pair[1])
        }
        (size,digest) = try asset(lines[2])
        _ = try asset(lines[3])
    }

    func verify(_ data: Data) throws {
        guard data.count == size,
              SHA256.hash(data: data).map({ String(format: "%02x", $0) }).joined() == digest
        else {throw Failure.invalid}
    }
}

// A private, cookie-free session sends no session titles, tokens, file paths or account identifiers.
private final class Transfer: NSObject, URLSessionDataDelegate, @unchecked Sendable {
    static func allowed(_ url: URL?) -> Bool {
        guard let u = url, u.scheme == "https", u.user == nil, u.password == nil,
              u.port == nil || u.port == 443 else {return false}
        return ["github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com",
                "github-releases.githubusercontent.com"].contains(u.host)
    }

    let limit: Int
    private let done = DispatchSemaphore(value: 0)
    private var body = Data()
    private var valid = false
    private var redirects = 0
    init(_ limit: Int) { self.limit = limit }

    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        redirects += 1
        completionHandler(redirects <= 5 && Self.allowed(request.url) ? request : nil)
    }
    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive response: URLResponse,
                    completionHandler: @escaping (URLSession.ResponseDisposition) -> Void) {
        valid = Self.allowed(response.url) && (response as? HTTPURLResponse)?.statusCode == 200 &&
                response.expectedContentLength <= Int64(limit)
        completionHandler(valid ? .allow : .cancel)
    }
    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        guard valid, data.count <= limit - body.count else {valid = false; dataTask.cancel(); return}
        body.append(data)
    }
    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        if error != nil {valid = false}
        done.signal()
    }
    func get(_ url: URL) throws -> Data {
        guard Self.allowed(url) else {throw Failure.invalid}
        let config = URLSessionConfiguration.ephemeral
        config.urlCache = nil
        config.httpCookieStorage = nil
        config.urlCredentialStorage = nil
        config.httpShouldSetCookies = false
        config.timeoutIntervalForRequest = 20
        config.timeoutIntervalForResource = 120
        config.httpAdditionalHeaders = ["User-Agent":"Codex-Context-Panel-Updater","Accept":"application/octet-stream"]
        let session = URLSession(configuration: config, delegate: self, delegateQueue: nil)
        defer {session.invalidateAndCancel()}
        session.dataTask(with: url).resume()
        guard done.wait(timeout: .now()+125) == .success, valid, !body.isEmpty else {throw Failure.download}
        return body
    }
}

private func command(_ executable: URL, _ args: [String]) throws {
    let task = Process()
    task.executableURL = executable
    task.arguments = args
    task.environment = ProcessInfo.processInfo.environment.filter {
        ["HOME","USER","LOGNAME","TMPDIR","LANG","__CF_USER_TEXT_ENCODING"].contains($0.key)
    }
    task.environment?["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin"
    task.currentDirectoryURL = URL(fileURLWithPath: "/")
    task.standardInput = FileHandle.nullDevice
    task.standardOutput = FileHandle.nullDevice
    task.standardError = FileHandle.nullDevice
    try task.run()
    task.waitUntilExit()
    if task.terminationStatus != 0 {throw Failure.install}
}

private struct Updater {
    let cache: URL
    let current: Version
    var disabled: URL {cache.appendingPathComponent("updates-disabled")}
    var pending: URL {cache.appendingPathComponent("pending-update.txt")}
    var zip: URL {cache.appendingPathComponent("pending-update.zip")}
    var enabled: Bool {!files.fileExists(atPath: disabled.path)}
    var record: UpdateState
    var foreground: Bool {NSWorkspace.shared.frontmostApplication?.bundleIdentifier == "com.openai.codex"}

    init(_ directory: URL, _ version: Version) {
        cache = directory
        current = version
        record = UpdateState.read(directory, version: version.text)
    }

    mutating func phase(_ name: String, _ target: String? = nil) throws {
        record.phase = name
        record.target = target
        try JSONEncoder().encode(record).write(to: cache.appendingPathComponent("update-state.json"), options: .atomic)
    }
    func discard() {
        try? files.removeItem(at: pending)
        try? files.removeItem(at: zip)
    }

    mutating func apply() throws {
        guard enabled, !foreground, files.fileExists(atPath: pending.path) else {return}
        let release = try Release(Data(contentsOf: pending))
        guard release.version > current else {discard(); try phase("current"); return}
        guard (try files.attributesOfItem(atPath: zip.path)[.size] as? NSNumber)?.intValue == release.size
        else {throw Failure.invalid}
        let data = try Data(contentsOf: zip)
        try release.verify(data)
        // Extract only the exact bytes we verified, in a private directory.
        let work = cache.appendingPathComponent("apply-"+UUID().uuidString)
        try files.createDirectory(at: work, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        defer {try? files.removeItem(at: work)}
        let archive = work.appendingPathComponent("verified.zip")
        try data.write(to: archive, options: .withoutOverwriting)
        let app = work.appendingPathComponent("Codex Context Panel.app")
        try command(URL(fileURLWithPath:"/usr/bin/ditto"), ["-x","-k",archive.path,work.path])
        try command(URL(fileURLWithPath:"/usr/bin/codesign"), ["--verify","--strict","--deep",app.path])
        let resources = app.appendingPathComponent("Contents/Resources")
        guard enabled, !foreground else {return}
        try phase("applying", release.version.text)
        try command(resources.appendingPathComponent("payload/scripts/runtime/bin/python3.13"),
                    ["-I","-B",resources.appendingPathComponent("packaged_install.py").path,
                     "--update",current.text,release.version.text])
        discard()
        record.current = release.version.text
        try phase("updated")
    }

    mutating func run(_ action: String) throws {
        let now = Date().timeIntervalSince1970
        if action == "--status" {
            var fields: [String: Any] = ["current":record.current, "enabled":enabled,
                                        "phase":record.phase, "checked":record.checked]
            fields["target"] = record.target
            print(String(decoding: try JSONSerialization.data(withJSONObject:fields), as: UTF8.self))
            return
        }
        if action == "--disable" {
            try Data().write(to: disabled, options: .atomic)
            discard()
            try phase("idle")
            return
        }
        if action == "--enable", !enabled {try files.removeItem(at: disabled)}
        guard enabled || action == "--check" else {return}
        let lock = open(cache.appendingPathComponent("update.lock").path, O_RDWR | O_CREAT | O_NOFOLLOW, 0o600)
        guard lock >= 0 else {throw Failure.busy}
        defer {close(lock)}
        guard flock(lock, LOCK_EX | LOCK_NB) == 0 else {return}
        do {
            if action == "--apply" {try apply(); return}
            if action == "--scheduled" && !record.due(at: now) {return}
            record.checked = now
            try phase("checking")
            let manifest = try Transfer(4096).get(URL(string:releases+"latest/download/updates-v1.txt")!)
            let release = try Release(manifest)
            guard current < release.version else {discard(); try phase("current"); return}
            guard enabled else {try phase("available", release.version.text); return}
            let data = try Transfer(release.size).get(release.url)
            try release.verify(data)
            guard enabled else {throw Failure.disabled}
            try data.write(to: zip, options:.atomic)
            try manifest.write(to: pending, options:.atomic)
            try phase("pending", release.version.text)
            if !enabled {discard(); return}
            try apply()
        } catch {
            discard()
            try? phase("failed")
            throw error
        }
    }
}

@main
private struct PanelUpdate {
    static func test() throws {
        let older = try Version("1.9.9"), latest = try Version("1.10.0")
        guard older < latest, !(latest < latest),
              (try? Version("v1.2.3")) == nil, (try? Version("1.0.3-beta")) == nil,
              (try? Version("01.0.3")) == nil, (try? Version("1.0.3/../")) == nil,
              (try? Release(Data("invalid".utf8))) == nil,
              !Transfer.allowed(URL(string:"http://github.com/")),
              !Transfer.allowed(URL(string:"https://github.com.invalid/")),
              !Transfer.allowed(URL(string:"https://github.com@other.example/")),
              Transfer.allowed(URL(string:releases)) else {throw Failure.invalid}
        var state = UpdateState(current: older.text, phase: "current", checked: 100)
        guard !state.due(at: 86499), state.due(at: 86500) else {throw Failure.invalid}
        state.phase = "failed"
        guard !state.due(at: 3699), state.due(at: 3700) else {throw Failure.invalid}
        let temp = files.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try files.createDirectory(at: temp, withIntermediateDirectories: false)
        defer {try? files.removeItem(at: temp)}
        var client = Updater(temp, older)
        try client.run("--disable")
        try client.run("--scheduled")
        guard !client.enabled, client.record.checked == 0 else {throw Failure.invalid}
        print("Update version, origin, schedule and opt-out checks passed")
    }

    static func main() {
        umask(0o077)
        let args = Array(CommandLine.arguments.dropFirst())
        do {
            if args == ["--test"] {try test(); return}
            if args.count == 3, args[0] == "--verify" {
                let release = try Release(Data(contentsOf:URL(fileURLWithPath:args[1])))
                try release.verify(Data(contentsOf:URL(fileURLWithPath:args[2])))
                print(release.version.text)
                return
            }
            guard args.count == 1, ["--check","--scheduled","--apply","--status","--enable","--disable"].contains(args[0]),
                  let executable = Bundle.main.executableURL else {throw Failure.invalid}
            let scripts = executable.deletingLastPathComponent()
            let version = try Version(String(contentsOf: scripts.appendingPathComponent("VERSION"),encoding:.utf8)
                .trimmingCharacters(in:.whitespacesAndNewlines))
            // Match the bundled Python installer's per-user home, including isolated test installs.
            guard let path = ProcessInfo.processInfo.environment["HOME"], path.hasPrefix("/") else {throw Failure.invalid}
            let home = URL(fileURLWithPath:path).standardizedFileURL
            guard scripts.standardizedFileURL.path == home.appendingPathComponent(".codex/skills/context-panel/scripts").path,
                  files.fileExists(atPath:scripts.deletingLastPathComponent().appendingPathComponent(".installed-context-panel").path)
            else {throw Failure.invalid}
            let cache = home.appendingPathComponent(".codex/cache/context-panel")
            try files.createDirectory(at: cache, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
            let attrs = try files.attributesOfItem(atPath: cache.path)
            guard attrs[.type] as? FileAttributeType == .typeDirectory,
                  (attrs[.ownerAccountID] as? NSNumber)?.uint32Value == getuid() else {throw Failure.invalid}
            var updater = Updater(cache, version)
            try updater.run(args[0])
            if args[0] == "--check" {try updater.run("--status")}
        } catch {
            FileHandle.standardError.write(Data("Update could not be completed.\n".utf8))
            exit(1)
        }
    }
}
