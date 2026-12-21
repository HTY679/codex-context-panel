import AppKit
import Foundation
import ApplicationServices

// The helper receives only the visible local thread's stats. Task text is requested on expansion.
final class DataFeed {
    let child=Process(), input=Pipe(), output=Pipe()
    var pending=Data()
    init(_ python:String,_ script:String) throws {
        child.executableURL=URL(fileURLWithPath:python)
        child.arguments=["-I","-B",script,"feed"]
        child.standardInput=input;child.standardOutput=output;child.standardError=FileHandle.nullDevice
        try child.run()
    }
    func request(_ type:String)->Snapshot? {
        guard child.isRunning else{return nil}
        do {try input.fileHandleForWriting.write(contentsOf:Data((type+"\n").utf8))} catch {return nil}
        while pending.firstIndex(of:10)==nil {
            let bytes=output.fileHandleForReading.availableData
            if bytes.isEmpty || pending.count>1048576 {return nil}
            pending.append(bytes)
        }
        let ix=pending.firstIndex(of:10)!
        let msg=pending.prefix(upTo:ix)
        pending.removeSubrange(...ix)
        return try? JSONDecoder().decode(Snapshot.self,from:msg)
    }
    func close() {
        try? input.fileHandleForWriting.close()
        if child.isRunning {child.terminate()}
    }
}

final class Controller:NSObject {
    let folder:URL, key:String, feed:DataFeed
    let locator=Locator()
    let view=SummaryView(frame:.zero)
    let work=DispatchQueue(label:"local.codex.summary-reader",qos:.utility)
    let panel=AttachedPanel(contentRect:CGRect(x:0,y:0,width:270,height:82),
                styleMask:[.nonactivatingPanel,.borderless],backing:.buffered,defer:false)
    var timer:Timer?
    var last:Anchor?
    var busy=false
    var inFeed=false
    var lastTick=Date.distantPast
    var lastWrite=Date.distantPast
    var state="starting"
    private var interfaceRequests=0
    var lastFrame:CGRect = .zero
    var sinceClosed:Date?
    private var updateProcess:Process?
    private var updateVersion=""
    private var updateTimer:Timer?
    private var lastUpdateAttempt=Date.distantPast
    private var backgroundSince:Date?
    private let updater:URL
    private var automatic:Bool {!FileManager.default.fileExists(atPath:folder.appendingPathComponent("updates-disabled").path)}

    private func requestUpdate(_ action:String) {
        if action != "--disable" && action != "--enable" && updateProcess?.isRunning == true {return}
        let task=Process()
        task.executableURL=updater
        task.arguments=[action]
        task.standardInput=FileHandle.nullDevice
        task.standardOutput=FileHandle.nullDevice
        task.standardError=FileHandle.nullDevice
        do {
            try task.run()
            if action != "--disable" {updateProcess=task}
        } catch {if action == "--check" {NSSound.beep()}}
    }

    private func prepareUpdates() {
        let versionFile=updater.deletingLastPathComponent().appendingPathComponent("VERSION")
        guard let version=try? String(contentsOf:versionFile,encoding:.utf8),
              FileManager.default.isExecutableFile(atPath:updater.path) else {return}
        updateVersion=version.trimmingCharacters(in:.whitespacesAndNewlines)
        view.updateState = { [weak self] in
            guard let self=self else {return ("",false,"")}
            let state=UpdateState.read(self.folder,version:self.updateVersion)
            let enabled=self.automatic
            let target=state.target.map { " → v"+$0 } ?? ""
            return ("v"+self.updateVersion+target,enabled,state.label(english:self.view.english,enabled:enabled))
        }
        view.toggleUpdates = { [weak self] in
            guard let self=self else {return}
            self.requestUpdate(self.automatic ? "--disable":"--enable")
        }
        view.checkUpdates = { [weak self] in self?.requestUpdate("--check") }
        // Run network and installation work outside the panel and its data feed.
        // Let the user finish reading the foreground chat before a panel restart.
        let timer=Timer(timeInterval:5,repeats:true) { [weak self] _ in
            guard let self=self else {return}
            let now=Date()
            if self.currentPid != 0 {self.backgroundSince=nil}
            else if self.backgroundSince == nil {self.backgroundSince=now}
            guard self.automatic && self.updateProcess?.isRunning != true else {return}
            if let since=self.backgroundSince, now.timeIntervalSince(since)>=4,
               FileManager.default.fileExists(atPath:self.folder.appendingPathComponent("pending-update.txt").path) {
                self.requestUpdate("--apply")
            } else if now.timeIntervalSince(self.lastUpdateAttempt)>900 {
                self.lastUpdateAttempt=now
                let state=UpdateState.read(self.folder,version:self.updateVersion)
                if state.due(at:now.timeIntervalSince1970) {self.requestUpdate("--scheduled")}
            }
        }
        timer.tolerance=0.5
        timer.fireDate=Date(timeIntervalSinceNow:15)
        updateTimer=timer
        RunLoop.main.add(timer,forMode:.common)
    }
    var tickCount=0
    var currentPid:pid_t {NSWorkspace.shared.frontmostApplication.flatMap {
        $0.bundleIdentifier=="com.openai.codex" ? $0.processIdentifier : nil
    } ?? 0}
    init(_ args:[String]) throws {
        updater=URL(fileURLWithPath:args[4]).deletingLastPathComponent().appendingPathComponent("PanelUpdate")
        folder=URL(fileURLWithPath:args[1],isDirectory:true); key=args[2]
        feed=try DataFeed(args[3],args[4])
        super.init()
        panel.configureInput()
        panel.hasShadow=false
        panel.isReleasedWhenClosed=false
        panel.isFloatingPanel=true; panel.level = .floating
        panel.hidesOnDeactivate=false; panel.becomesKeyOnlyIfNeeded=true
        panel.isMovable=false; panel.animationBehavior = .none
        panel.collectionBehavior=[.canJoinAllSpaces,.fullScreenAuxiliary,.ignoresCycle,.transient]
        panel.isExcludedFromWindowsMenu=true
        panel.contentView=view
        prepareUpdates()
        view.onChange = {[weak self] in
            guard let self=self else {return}
            self.render(); self.tick()
        }
    }
    var statusURL:URL {folder.appendingPathComponent("summary-state.json")}
    var leaseOK:Bool {(try? String(contentsOf:folder.appendingPathComponent("summary-lease"),encoding:.utf8))==key}
    func report(_ next:String) {
        let rect = panel.isVisible ? panel.frame : .zero
        if state==next && rect==lastFrame && Date().timeIntervalSince(lastWrite)<2 {return}
        state=next;lastFrame=rect;lastWrite=Date()
        var status:[String:Any]=["ts":Date().timeIntervalSince1970,"pid":Int(getpid()),"state":state,
                                 "trusted":AXIsProcessTrusted(),"visible":panel.isVisible,
                                 "expanded":view.expanded,"interfaceRequests":interfaceRequests]
        if panel.isVisible,let a=last {
            status["panel"]=[Int(rect.minX),Int(a.startY),Int(rect.width),Int(rect.height)]
            status["native"]=[Int(a.native.minX),Int(a.native.minY),Int(a.native.width),Int(a.native.height)]
            status["scroll"]=Int(view.scroll.rounded())
            status["scrollMax"]=Int(view.maxScroll.rounded())
            status["wheelEvents"]=view.wheelEvents
            status["language"]=view.english ? "en" : "zh"
            status["languageSource"]=a.headingEnglish == nil ? "system" : "summary"
            status["scrollbar"] = !view.rail.isHidden
        }
        if let out=try? JSONSerialization.data(withJSONObject:status) {
            try? out.write(to:statusURL,options:.atomic)
        }
    }
    func hide(_ reason:String) {
        if panel.isVisible {panel.orderOut(nil)}
        view.reset()
        last=nil;view.snapshot=nil
        report(reason)
    }
    func finish() {
        timer?.invalidate()
        updateTimer?.invalidate()
        panel.orderOut(nil)
        feed.close()
        if let raw=try? Data(contentsOf:statusURL),
           let st=try? JSONSerialization.jsonObject(with:raw) as? [String:Any],
           st["pid"] as? Int == Int(getpid()) {try? FileManager.default.removeItem(at:statusURL)}
        NSApp.terminate(nil)
    }
    func render() {
        guard let a=last, view.snapshot != nil, let mainHeight=NSScreen.screens.first?.frame.height,
              currentPid != 0 else {hide("inactive");return}
        let width = a.native.width-a.margin*2+12
        let h=view.layoutFor(width,a.available,a.headerHeight)
        guard h>0 else {hide("no-space");return}
        let rect=a.screenFrame(height:h,mainHeight:mainHeight)
        if rect != panel.frame {panel.setFrame(rect,display:false)}
        view.needsDisplay=true
        if !panel.isVisible {panel.orderFrontRegardless()}
        report("attached")
    }
    @objc func frontChanged(_ notification:Notification) {
        if currentPid==0 {hide("inactive")}
        else {tick()}
    }
    func tick() {
        if !leaseOK || !feed.child.isRunning {finish();return}
        guard AXIsProcessTrusted() else {hide("accessibility-unavailable"); return}
        let pid=currentPid
        tickCount+=1
        if pid==0 {
            hide("inactive")
            if tickCount%16==0 {
                if NSRunningApplication.runningApplications(withBundleIdentifier:"com.openai.codex").isEmpty {
                    if sinceClosed == nil {sinceClosed=Date()}
                    if Date().timeIntervalSince(sinceClosed!)>15 {finish()}
                } else {sinceClosed=nil}
            }
            if !busy && inFeed {
                busy=true;inFeed=false
                work.async { [self] in
                    _=feed.request("hide")
                    DispatchQueue.main.async {self.busy=false}
                }
            }
            return
        }
        sinceClosed=nil
        guard !busy else {
            // Hide stale content while a slow lookup finishes. Keep the document
            // position until we know whether the foreground thread has changed.
            if Date().timeIntervalSince(lastTick)>0.9 {
                if panel.isVisible {panel.orderOut(nil)}
                report("refreshing")
            }
            return
        }
        busy=true; lastTick=Date()
        let details=view.expanded
        let sent=inFeed
        work.async {[self] in
            let position=locator.locate(pid:pid)
            let reason=locator.missingReason, requests=locator.interfaceRequests
            var data:Snapshot?
            if let a=position {
                let title = Data(a.title.utf8).base64EncodedString()
                data=feed.request((details ? "details":"stats") + (a.english ? "-en ":" ") + title)
            }
            else if sent {_=feed.request("hide")}
            let snapshot=data
            DispatchQueue.main.async {[self] in
                busy=false; inFeed=position != nil
                guard currentPid==pid else {hide("inactive");return}
                interfaceRequests=requests
                guard let anchor=position else {hide(reason);return}
                guard let snap=snapshot else {hide("waiting-route");return}
                if let old = view.snapshot,old.serial != snap.serial {view.reset()}
                if view.expanded != details && view.snapshot != nil {return}
                if panel.isVisible && last==anchor && view.snapshot==snap {
                    report("attached")
                    return
                }
                last=anchor;view.english=anchor.english;view.snapshot=snap;render()
            }
        }
    }
    func start() {
        // Acknowledge launch even if the first AX lookup needs several seconds.
        report("starting")
        NSWorkspace.shared.notificationCenter.addObserver(self,selector:#selector(frontChanged(_:)),
                  name:NSWorkspace.didActivateApplicationNotification,object:nil)
        let t=Timer(timeInterval:0.36,repeats:true){[weak self] _ in self?.tick()}
        t.tolerance=0.04;timer=t
        RunLoop.main.add(t,forMode:.common)
        tick()
    }
}

let app=NSApplication.shared
app.setActivationPolicy(.prohibited)
let args=CommandLine.arguments
if args.count==2 && args[1]=="--test" {
    runTests()
    exit(0)
}
guard args.count==5 else {exit(2)}
let control=try Controller(args)
control.start()
app.run()
