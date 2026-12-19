import AppKit
import ApplicationServices
import Foundation

// Called only on a Codex launch (or when the observer comes up after Codex).
struct LaunchGate {
    var handled:pid_t?
    mutating func shouldStart(_ pid:pid_t?, trusted:Bool)->Bool {
        guard let current=pid else {handled=nil; return false}
        guard trusted, current != handled else {return false}
        handled=current
        return true
    }
}
let args = CommandLine.arguments
if args.contains("--test") {
    var gate=LaunchGate()
    precondition(!gate.shouldStart(nil,trusted:true))
    precondition(!gate.shouldStart(123,trusted:false))
    precondition(gate.shouldStart(123,trusted:true))
    precondition(!gate.shouldStart(123,trusted:true))
    precondition(!gate.shouldStart(nil,trusted:true))
    precondition(gate.shouldStart(456,trusted:true))
    precondition(gate.shouldStart(789,trusted:true))
    print("Launch, trust, duplicate, quit and relaunch checks passed")
    exit(0)
}
let app = NSApplication.shared
app.setActivationPolicy(.prohibited)
final class Observer:NSObject {
    let target="com.openai.codex"
    let center=NSWorkspace.shared.notificationCenter
    let home=FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".codex")
    var cache:URL { home.appendingPathComponent("cache/context-panel") }
    var state:URL { cache.appendingPathComponent("autostart-state.json") }
    var gate=LaunchGate()
    var timer:Timer?
    var child:Process?
    var last=""

    func report(_ value:String, _ trusted:Bool) {
        let record:[String:Any]=["state":value,"trusted":trusted,"pid":Int(getpid()),"client":gate.handled ?? 0]
        if last==value && FileManager.default.fileExists(atPath:state.path) {return}
        if let data=try? JSONSerialization.data(withJSONObject:record) {
            try? data.write(to:state,options:.atomic)
            last=value
        }
    }
    @objc func changed(_ event:Notification) {
        guard let client=event.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication,
              client.bundleIdentifier==target else {return}
        if event.name==NSWorkspace.didTerminateApplicationNotification {
            gate.handled=nil
        }
        DispatchQueue.main.asyncAfter(deadline:.now()+0.2) { [weak self] in self?.reconcile() }
    }
    func reconcile() {
        let pid=NSRunningApplication.runningApplications(withBundleIdentifier:target).first(where:{!$0.isTerminated})?.processIdentifier
        let trusted=AXIsProcessTrusted()
        guard let pid=pid else {
            gate.handled=nil
            timer?.invalidate();timer=nil
            report("waiting-codex",trusted)
            return
        }
        guard trusted else {
            report("waiting-accessibility",false)
            // Explicit opt-in during setup, only once. The user controls the switch in System Settings.
            let prompt=cache.appendingPathComponent("ask-accessibility-once")
            if FileManager.default.fileExists(atPath:prompt.path) {
                try? FileManager.default.removeItem(at:prompt)
                let opts=[kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String:true]
                _=AXIsProcessTrustedWithOptions(opts as CFDictionary)
            }
            if timer == nil {
                timer=Timer.scheduledTimer(withTimeInterval:3,repeats:true){[weak self] _ in self?.reconcile()}
                timer?.tolerance=0.5
            }
            return
        }
        timer?.invalidate();timer=nil
        guard child==nil,gate.shouldStart(pid,trusted:true) else {return}
        let tool=home.appendingPathComponent("skills/context-panel/scripts/summary.py")
        let p=Process()
        #if PACKAGED
        p.executableURL=tool.deletingLastPathComponent().appendingPathComponent("runtime/bin/python3.13")
        #else
        p.executableURL=URL(fileURLWithPath:"/usr/bin/python3")
        #endif
        p.arguments=["-I","-B",tool.path,"auto"]
        p.standardInput=FileHandle.nullDevice
        p.standardOutput=FileHandle.nullDevice
        p.standardError=FileHandle.nullDevice
        p.terminationHandler={ [weak self] proc in
            DispatchQueue.main.async {
                guard let self=self else {return}
                self.child=nil
                guard self.gate.handled==pid else {self.reconcile();return}
                self.report(proc.terminationStatus==0 ? "started" : "launch-failed",true)
            }
        }
        do {try p.run();child=p;report("starting",true)}
        catch {report("launch-failed",true)}
    }
    func start() {
        center.addObserver(self,selector:#selector(changed(_:)),name:NSWorkspace.didLaunchApplicationNotification,object:nil)
        center.addObserver(self,selector:#selector(changed(_:)),name:NSWorkspace.didTerminateApplicationNotification,object:nil)
        center.addObserver(self,selector:#selector(changed(_:)),name:NSWorkspace.didActivateApplicationNotification,object:nil)
        reconcile()
    }
}
let watcher=Observer()
watcher.start()
app.run()
