import AppKit

// The installer runs before the panel has access to the Codex Summary.
private let english = !(Locale.preferredLanguages.first ?? "en").lowercased().hasPrefix("zh")
private func text(_ zh: String, _ en: String) -> String { english ? en : zh }

private struct Installation: Decodable {
    let loaded: Bool
    let trusted: Bool?
    let client: Int?
}

private struct InstallationError: LocalizedError {
    let message: String
    var errorDescription: String? { message }
}

private func installer(check: Bool) throws -> Process {
    let files = FileManager.default
    guard let resources = Bundle.main.resourceURL else { throw CocoaError(.fileNoSuchFile) }
    let python = resources.appendingPathComponent("payload/scripts/runtime/bin/python3.13")
    let script = resources.appendingPathComponent("packaged_install.py")
    guard files.isExecutableFile(atPath: python.path), files.isReadableFile(atPath: script.path) else {
        throw InstallationError(message: text("安装包不完整。请重新下载并解压，再打开安装应用。",
            "The installer is incomplete. Download the ZIP again and unzip it before opening the app."))
    }
    let child = Process()
    child.executableURL = python
    child.arguments = ["-I", "-B", script.path] + (check ? ["--check"] : [])
    child.currentDirectoryURL = resources
    let allowed = ["HOME", "USER", "LOGNAME", "TMPDIR", "LANG", "__CF_USER_TEXT_ENCODING"]
    var environment = ProcessInfo.processInfo.environment.filter { allowed.contains($0.key) }
    environment["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin"
    environment["CONTEXT_PANEL_LANG"] = english ? "en" : "zh"
    child.environment = environment
    child.standardInput = FileHandle.nullDevice
    return child
}

// Anonymous files keep diagnostics private and avoid waiting for pipe EOF from a launched helper.
private func capture() throws -> FileHandle {
    var path = Array(FileManager.default.temporaryDirectory.appendingPathComponent("panel-XXXXXX").path.utf8CString)
    let fd = mkstemp(&path)
    guard fd >= 0 else { throw CocoaError(.fileWriteUnknown) }
    unlink(path)
    return FileHandle(fileDescriptor: fd, closeOnDealloc: true)
}

private func lastLine(_ file: FileHandle) throws -> String {
    let length = try file.seekToEnd()
    try file.seek(toOffset: length > 8192 ? length - 8192 : 0)
    let data = try file.read(upToCount: 8192) ?? Data()
    return String(decoding: data, as: UTF8.self).split(whereSeparator: \.isNewline).last.map(String.init) ?? ""
}

private func install() throws -> Installation {
    let child = try installer(check: false)
    let output = try capture(), errors = try capture()
    child.standardOutput = output
    child.standardError = errors
    try child.run()
    child.waitUntilExit()
    guard child.terminationStatus == 0 else {
        let detail = try lastLine(errors).trimmingCharacters(in: .whitespaces)
        throw InstallationError(message: detail.isEmpty
            ? text("安装程序意外退出。请重新下载完整安装包并重试。",
                   "The installer quit unexpectedly. Download the ZIP again and retry.")
            : String(detail.prefix(144)))
    }
    let data = Data(try lastLine(output).utf8)
    guard let state = try? JSONDecoder().decode(Installation.self, from: data), state.loaded else {
        throw InstallationError(message: text("无法确认启动助手的状态。请在当前 Mac 登录账户中重新打开安装应用。",
            "Could not verify the startup helper. Reopen the installer from your Mac account."))
    }
    return state
}

private final class InstallerUI: NSObject, NSApplicationDelegate {
    private let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 444, height: 262),
                                  styleMask: [.titled, .closable, .miniaturizable],
                                  backing: .buffered, defer: false)
    private let symbol = NSImageView()
    private let heading = NSTextField(labelWithString: "")
    private let message = NSTextField(wrappingLabelWithString: "")
    private let progress = NSProgressIndicator()
    private let actions = NSStackView()
    private var installing = true

    func applicationDidFinishLaunching(_ notification: Notification) {
        window.title = "Codex Context Panel"
        window.titlebarAppearsTransparent = true
        window.isReleasedWhenClosed = false
        window.standardWindowButton(.closeButton)?.isEnabled = false
        window.standardWindowButton(.zoomButton)?.isEnabled = false
        symbol.symbolConfiguration = .init(pointSize: 39, weight: .medium)
        heading.font = .systemFont(ofSize: 21, weight: .semibold)
        message.font = .systemFont(ofSize: 14)
        message.alignment = .center
        message.textColor = .secondaryLabelColor
        message.preferredMaxLayoutWidth = 380
        message.isSelectable = true
        progress.style = .bar
        progress.isIndeterminate = true
        progress.controlSize = .small
        actions.orientation = .horizontal
        actions.spacing = 10
        actions.isHidden = true
        let stack = NSStackView(views: [symbol, heading, message, progress, actions])
        stack.orientation = .vertical
        stack.alignment = .centerX
        stack.spacing = 13
        stack.setCustomSpacing(22, after: message)
        stack.translatesAutoresizingMaskIntoConstraints = false
        let view = window.contentView!
        view.addSubview(stack)
        NSLayoutConstraint.activate([
            stack.centerXAnchor.constraint(equalTo: view.centerXAnchor),
            stack.centerYAnchor.constraint(equalTo: view.centerYAnchor, constant: -6),
            message.widthAnchor.constraint(equalToConstant: 380),
            progress.widthAnchor.constraint(equalToConstant: 240)
        ])
        show("sidebar.right", .controlAccentColor, text("正在安装上下文面板", "Installing Context Panel"),
             text("正在为当前账户配置面板和启动助手…", "Setting up the panel and startup helper for your account…"))
        progress.startAnimation(nil)
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        DispatchQueue.global(qos: .userInitiated).async {
            let result = Result { try install() }
            DispatchQueue.main.async { self.finish(result) }
        }
    }

    private func show(_ icon: String, _ color: NSColor, _ title: String, _ text: String) {
        symbol.image = NSImage(systemSymbolName: icon, accessibilityDescription: nil)
        symbol.contentTintColor = color
        heading.stringValue = title
        message.stringValue = text
    }

    private func finish(_ result: Result<Installation, Error>) {
        installing = false
        progress.stopAnimation(nil)
        progress.isHidden = true
        window.standardWindowButton(.closeButton)?.isEnabled = true
        let done = NSButton(title: text("完成", "Done"), target: self, action: #selector(close))
        done.keyEquivalent = "\r"
        actions.addArrangedSubview(done)
        switch result {
        case .success(let state) where state.trusted == true:
            let next = (state.client ?? 0) == 0 ? "打开 Codex，进入本地对话" : "在 Codex 中进入本地对话"
            show("checkmark.circle.fill", .systemGreen, text("上下文面板已安装", "Context Panel is installed"),
                 text(next + "，固定右侧「摘要」，点击「上下文」即可查看用量。以后会随 Codex 自动启动。",
                      "Open a local chat in Codex, pin Summary on the right, then click Context. The panel starts automatically with Codex."))
        case .success:
            show("hand.raised.fill", .controlAccentColor, text("已安装，请允许辅助功能", "Allow Accessibility access"),
                 text("打开 Codex，在辅助功能中允许「Codex 上下文助手」，让面板定位摘要。回到本地对话，固定右侧「摘要」即可查看「上下文」。",
                      "Open Codex and allow “Codex 上下文助手” in Accessibility so the panel can find Summary. Then pin Summary in a local chat."))
            done.keyEquivalent = "\u{1b}"
            let settings = NSButton(title: text("打开辅助功能设置", "Open Accessibility Settings"), target: self, action: #selector(openSettings))
            settings.keyEquivalent = "\r"
            actions.addArrangedSubview(settings)
        case .failure(let error):
            show("exclamationmark.triangle.fill", .systemOrange, text("安装未完成", "Installation failed"), error.localizedDescription)
            done.title = text("关闭", "Close")
        }
        actions.isHidden = false
    }

    @objc private func openSettings() {
        let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility")!
        if !NSWorkspace.shared.open(url) {
            message.stringValue = text("请打开「系统设置 → 隐私与安全性 → 辅助功能」，允许「Codex 上下文助手」。",
                                       "In System Settings → Privacy & Security → Accessibility, allow “Codex 上下文助手”.")
        }
    }

    @objc private func close() { NSApp.terminate(nil) }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        installing ? .terminateCancel : .terminateNow
    }
}

let arguments = CommandLine.arguments.dropFirst().filter { !$0.hasPrefix("-psn_") }
if arguments == ["--check"] {
    do {
        let child = try installer(check: true)
        try child.run()
        child.waitUntilExit()
        exit(child.terminationStatus)
    } catch {
        FileHandle.standardError.write(Data((error.localizedDescription + "\n").utf8))
        exit(1)
    }
}
guard arguments.isEmpty else { exit(64) }
let app = NSApplication.shared
private let ui = InstallerUI()
app.delegate = ui
app.setActivationPolicy(.regular)
app.run()
