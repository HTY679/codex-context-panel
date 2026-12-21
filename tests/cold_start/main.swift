import AppKit

// Exercise the production locator against fresh Chromium processes. Never
// attach to an existing browser profile or change Codex's foreground window.
func pause(_ seconds:TimeInterval) {
    RunLoop.current.run(until: Date(timeIntervalSinceNow:seconds))
}

enum TestError:Error { case launch, missing, unstable }

let browser=URL(fileURLWithPath:CommandLine.arguments[1])
let fixture=URL(fileURLWithPath:CommandLine.arguments[2])
let probe=Locator()
guard AXIsProcessTrusted(), browser.lastPathComponent=="Google Chrome for Testing.app",
      FileManager.default.fileExists(atPath:fixture.path) else {exit(2)}

func launch(_ scenario:String) throws {
    let profile=FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    try FileManager.default.createDirectory(at:profile,withIntermediateDirectories:false)
    let options=NSWorkspace.OpenConfiguration()
    options.activates=false
    options.createsNewApplicationInstance=true
    options.arguments=["--no-first-run","--no-default-browser-check","--disable-background-networking",
                       "--disable-sync","--disable-component-update","--disable-default-apps",
                       "--disable-extensions","--user-data-dir="+profile.path,"--window-size=920,650",
                       "--app="+fixture.absoluteString+"#"+scenario]
    let existing=Set(NSWorkspace.shared.runningApplications.map { $0.processIdentifier })
    var launched:NSRunningApplication?
    NSWorkspace.shared.openApplication(at:browser,configuration:options) { app,_ in launched=app }
    for _ in 0..<100 where launched==nil {pause(0.1)}
    guard let client=launched,!existing.contains(client.processIdentifier) else {throw TestError.launch}
    defer {
        if !client.isTerminated {_=client.terminate()}
        for _ in 0..<40 where !client.isTerminated {pause(0.1)}
        if client.isTerminated {try? FileManager.default.removeItem(at:profile)}
    }
    let start=ProcessInfo.processInfo.systemUptime
    var attached=false, disappeared=false, stable=0
    for _ in 0..<50 {
        pause(0.32)
        let anchor=probe.locate(pid:client.processIdentifier)
        guard !client.isTerminated else {throw TestError.launch}
        if let a=anchor {
            guard a.native.width==300, a.english==(scenario != "delayed") else {throw TestError.unstable}
            if !attached {
                print(scenario,"attached after",String(format:"%.2fs",ProcessInfo.processInfo.systemUptime-start),
                      "interface requests",probe.interfaceRequests)
                attached=true
            }
            if scenario != "rebuild" || disappeared {
                stable+=1
                if stable>=5 {
                    guard probe.interfaceRequests<=1 else {throw TestError.unstable}
                    return
                }
            }
        } else if attached {
            guard scenario=="rebuild", !disappeared || stable==0 else {throw TestError.unstable}
            if probe.missingReason=="no-summary" {disappeared=true}
        }
    }
    print("not ready:",scenario,probe.missingReason,probe.interfaceRequests)
    throw TestError.missing
}

do {
    for scenario in ["immediate","delayed","rebuild"] { try launch(scenario) }
    print("Cold start, delayed Summary, renderer rebuild and process replacement passed")
} catch {
    print("Cold start test failed:",error)
    exit(1)
}
