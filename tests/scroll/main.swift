// Hidden-window integration test. Events stay in this process and are never
// posted to the system. This exercises local dispatch, not WindowServer hit testing.
import AppKit

let path=CommandLine.arguments[1]
func check(_ condition:Bool,_ message:String) {
    if !condition {
        FileHandle.standardError.write(Data("[\(path)] \(message)\n".utf8))
        exit(1)
    }
}
check(["window","document"].contains(path),"Choose document or window")
let app=NSApplication.shared
app.setActivationPolicy(.prohibited)
let panel=AttachedPanel(contentRect:CGRect(x:0,y:0,width:270,height:82),
    styleMask:[.nonactivatingPanel,.borderless],backing:.buffered,defer:false)
panel.configureInput()
panel.hasShadow=false
panel.isReleasedWhenClosed=false
panel.isFloatingPanel=true
panel.level = .floating
panel.hidesOnDeactivate=false
panel.becomesKeyOnlyIfNeeded=true
panel.isMovable=false
panel.animationBehavior = .none
panel.collectionBehavior=[.canJoinAllSpaces,.fullScreenAuxiliary,.ignoresCycle,.transient]
panel.isExcludedFromWindowsMenu=true
check(!panel.ignoresMouseEvents && panel.backgroundColor.alphaComponent>0,"Input needs a nontransparent surface")

let view=SummaryView(frame:.zero)
panel.contentView=view
let scrollView=view.subviews.compactMap{$0 as? NSScrollView}.first!
var data=Snapshot(serial:1,used:150000,capacity:258400,compactions:2,model:"gpt-example",cached:147000)
var summaryHeight:CGFloat=240
var windowX:CGFloat=0
func render() {
    let anchor=Anchor(CGRect(x:1171+windowX,y:79,width:299,height:summaryHeight),
                      CGRect(x:1171+windowX,y:79,width:299,height:877),
                      CGRect(x:windowX,y:33,width:1470,height:923))!
    view.snapshot=data
    let h=view.layoutFor(anchor.native.width-anchor.margin*2+12,anchor.available,anchor.headerHeight)
    let rect=anchor.screenFrame(height:h,mainHeight:956)
    if panel.frame != rect {panel.setFrame(rect,display:false)}
    view.needsDisplay=true
    view.layoutSubtreeIfNeeded()
    check(!panel.isVisible && !panel.isKeyWindow,"Test window must remain hidden")
}
view.onChange=render

func receiver(_ point:CGPoint)->NSView {
    check(view.bounds.contains(point),"Target outside panel \(point)")
    return view.hitTest(view.convert(point,to:view.superview))!
}

// AppKit discards native clicks sent to a hidden window before they
// reach the view hierarchy. Click the actual hit-tested receiver.
func click(_ y:CGFloat) {
    let point=CGPoint(x:42,y:y)
    let event=NSEvent.mouseEvent(with:.leftMouseDown,location:view.convert(point,to:nil),
        modifierFlags:[],timestamp:ProcessInfo.processInfo.systemUptime,
        windowNumber:panel.windowNumber,context:nil,eventNumber:1,clickCount:1,pressure:1)!
    receiver(point).mouseDown(with:event)
}

func wheel(_ delta:Int32,at y:CGFloat,units:CGScrollEventUnit = .pixel) {
    let point=CGPoint(x:120,y:y)
    let location=view.convert(point,to:nil)
    let raw=CGEvent(scrollWheelEvent2Source:nil,units:units,wheelCount:1,wheel1:delta,wheel2:0,wheel3:0)!
    // Windowless synthetic events report AppKit coordinates relative to
    // the main screen. Make the resulting value match our local click point.
    raw.location=CGPoint(x:location.x,y:NSScreen.screens.first!.frame.height-location.y)
    let event=NSEvent(cgEvent:raw)!
    check(event.locationInWindow == location,"Wheel coordinate conversion failed")
    let before=view.scroll
    let contentOrigin=scrollView.documentView!.convert(CGPoint.zero,to:view)
    if path=="window" {
        panel.sendEvent(event)
    } else {
        receiver(point).scrollWheel(with:event)
    }
    RunLoop.main.run(until:Date().addingTimeInterval(0.24))
    let after=view.scroll
    print("[\(path)] y=\(y) delta=\(delta) scroll=\(before) -> \(after) max=\(view.maxScroll)")
    check(delta<0 ? after>before : after<before,"Scroll did not move in requested direction")
    let now=scrollView.documentView!.convert(CGPoint.zero,to:view)
    check(abs((contentOrigin.y-now.y)-(after-before))<1,"Document did not move with offset")
    check(after >= -1 && after<=view.maxScroll+1,"Scroll escaped bounds")
}

render()
check(!view.expanded && scrollView.isHidden,"Should start collapsed")
click(14)
check(view.expanded,"Header click did not expand")
data.trend=[120000,150000]
data.composition=["user":200,"assistant":1000,"files":500,"tools":100000,"other":48300]
let tasks=(0..<12).map { index in
    Snapshot.Entry(text:String(repeating:"材料第\(index)条，详细任务描述。",count:4),at:"2026-12-19T12:34:56.100Z")
}
data.timeline = .init(goals:tasks,done:[.init(text:"已验证滚动",at:"")],decisions:[])
render()
check(!scrollView.isHidden,"Details missing after data refresh")
click(view.row(0).midY-view.scroll)
check(view.selection==0 && view.maxScroll>500,"Long task list should overflow")
wheel(-100,at:185)
let saved=view.scroll
let oldFrame=panel.frame
summaryHeight+=135
windowX-=90
data.cached=148000
data.timeline?.done.append(.init(text:"已验证更新",at:""))
render()
render()
check(oldFrame.origin != panel.frame.origin && oldFrame.height>panel.frame.height,"Test must resize and reposition the window")
check(abs(saved-view.scroll)<1 && view.selection==0,"Data refresh lost position or disclosure state")
wheel(-60,at:250)
wheel(-1,at:190,units:.line)
wheel(50,at:34)
wheel(-5000,at:180)
check(abs(view.scroll-view.maxScroll)<1,"Cannot scroll to bottom")
click(view.row(3).midY-view.scroll)
check(view.selection==3 && view.scroll<=view.maxScroll+1,"Could not select last row after scrolling")
click(14)
check(!view.expanded && view.scroll==0 && !panel.isVisible,"Header collapse failed")
print("[\(path)] passed")
