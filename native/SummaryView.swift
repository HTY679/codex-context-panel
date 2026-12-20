import AppKit

struct Snapshot: Decodable, Equatable {
    var serial:Int
    var used:Int?
    var capacity:Int?
    var compactions:Int?
    var model:String?
    var updated:String?
    var cached:Int?
    var trend:[Int]?
    var composition:[String:Int]?

    struct Entry:Decodable, Equatable {
        var text:String
        var at:String
        var parent:String?
    }
    struct Timeline:Decodable, Equatable {
        var goals,done,decisions:[Entry]
    }
    struct Repository:Decodable, Equatable {
        struct Branch:Decodable, Equatable {
            var name:String
            var current,remote:Bool
        }
        var repo,host,current:String
        var branches:[Branch]
        var total:Int
    }
    var timeline:Timeline?
    var git:Repository?
    struct Part:Decodable, Equatable {
        let name:String
        let tokens:Int
    }
    var fileParts:[Part]?
    var toolParts:[Part]?
    var fileRows:[Portion] {ranked(fileParts,category:"files")}
    var toolRows:[Portion] {ranked(toolParts,category:"tools")}
    private func ranked(_ parts:[Part]?,category:String)->[Portion] {
        guard let parts=parts,let total=composition?[category],total>0 else {return []}
        var remaining=total
        var rows:[Portion]=[]
        for part in parts {
            guard part.tokens>0,part.tokens<=remaining,
                  !part.name.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty,
                  part.name.rangeOfCharacter(from:.controlCharacters)==nil else {return []}
            remaining-=part.tokens
            rows.append(Portion(name:part.name,count:part.tokens,fraction:Double(part.tokens)/Double(total)))
        }
        // Only present a ranking from the same input as this category's total.
        return remaining==0 ? rows.sorted{$0.count>$1.count} : []
    }
    var otherParts:[String:Int]?
    var otherFlags:[String]?
    var otherRows:[Portion] {otherRows(english:false)}
    func otherRows(english:Bool)->[Portion] {
        guard let values=otherParts, let total=composition?["other"], total>0 else {return []}
        let categories=[
            ("definitions","工具定义与目录","工具定义","Tool definitions and catalog","Tool defs"),
            ("skills","技能说明","技能说明","Skill instructions","Skills"),
            ("memory","记忆摘要","记忆摘要","Memory summary","Memory"),
            ("instructions","系统与运行规则","系统规则","System and runtime rules","Rules"),
            ("workspace","项目与环境","项目与环境","Workspace and environment","Workspace"),
            ("agents","子智能体消息","子智能体","Subagent messages","Agents"),
            ("summary","压缩摘要","压缩摘要","Compaction summary","Summary"),
            ("unknown","未细分","未细分","Unclassified","Unclassified")
        ]
        var left=total, items:[Portion]=[]
        for (key,zh,shortZh,en,shortEn) in categories {
            guard let n=values[key], n != 0 else {continue}
            guard n>0, n<=left else {return []}
            left-=n
            items.append(Portion(name:english ? en : zh,count:n,fraction:Double(n)/Double(total),
                                 shortName:english ? shortEn : shortZh))
        }
        return left==0 ? items : []
    }
    struct Portion {
        let name:String
        let count:Int
        let fraction:Double
        var shortName:String?
        func label(width:CGFloat,font:NSFont)->String {
            guard let shortName=shortName,
                  (name as NSString).size(withAttributes:[.font:font]).width>width else {return name}
            return shortName
        }
        var tokens:String {count.formatted(.number.locale(Locale(identifier:"en_US")))}
        var share:String {
            if count==0 {return "0%"}
            if fraction<0.001 {return "<0.1%"}
            if fraction==1 {return "100%"}
            if fraction>0.999 {return ">99.9%"}
            return String(format:"%.1f%%",fraction*100)
        }
    }
    var portions:[Portion] {portions(english:false)}
    func portions(english:Bool)->[Portion] {
        guard let values=composition, let total=used, total>0 else {return []}
        let categories=[("user","用户消息","User messages","User"),
                        ("assistant","模型回复","Model replies","Replies"),
                        ("files","读取文件","Files read","Files"),
                        ("tools","工具调用","Tool calls","Tools"),
                        ("other","其他","Other","Other")]
        // Only compare categories with the same request's input, never with the window limit.
        var remaining=total
        var result:[Portion]=[]
        for (key,zh,en,shortEn) in categories {
            guard let n=values[key], n>=0, n<=remaining else {return []}
            remaining-=n
            result.append(Portion(name:english ? en : zh,count:n,fraction:Double(n)/Double(total),
                                  shortName:english ? shortEn : nil))
        }
        return remaining==0 ? result : []
    }
    var cacheCount:Int? {
        guard let c=cached,let n=used,c>=0,c<=n else {return nil}
        return c
    }
    var freshCount:Int? {
        guard let c=cacheCount,let n=used else {return nil}
        return n-c
    }
    var movement:String {movement(english:false)}
    func movement(english:Bool)->String {
        guard let t=trend,t.count>1,let first=t.first,let last=t.last else {return ""}
        let delta=last-first
        return delta==0 ? (english ? "No change" : "持平") : (delta>0 ? "+" : "−")+number(abs(delta))
    }
    var goals:[String]?
    var files:[String]?
    var decisions:[String]?
    var done:[String]?
    var todo:[String]?
    var rows:[[String]] {
        [timeline?.goals.map{$0.text} ?? goals ?? [], files ?? [],
         timeline?.decisions.map{$0.text} ?? decisions ?? [],
         timeline?.done.map{$0.text} ?? done ?? [], todo ?? [], git?.branches.map{$0.name} ?? []]
    }
    var ratio:Double? {
        guard let u=used, let c=capacity, c>0 else {return nil}
        return min(1,max(0,Double(u)/Double(c)))
    }
    var percent:String {ratio.map{String(format:"%.1f%%",$0*100)} ?? "—"}
    var remaining:Int? {
        guard let u=used,let c=capacity else {return nil}
        return max(0,c-u)
    }
    func modelName(english:Bool)->String {
        let name = model ?? (english ? "Waiting for usage" : "等待用量记录")
        return name.replacingOccurrences(of:"gpt-",with:"GPT-")
            .replacingOccurrences(of:"-astra",with:" Astra")
            .replacingOccurrences(of:"-codex",with:" Codex")
            .replacingOccurrences(of:"-mini",with:" mini").replacingOccurrences(of:"-pro",with:" Pro")
    }
    func number(_ count:Int?)->String {
        guard let count=count else {return "—"}
        if count<1000 {return String(count)}
        let scale = count>=1000000 ? 1000000.0 : 1000.0
        let n = String(format:"%.1f",Double(count)/scale)
        return (n.hasSuffix(".0") ? String(n.dropLast(2)) : n) + (scale>1000 ? "M" : "K")
    }
    func counts(english:Bool)->String {
        let times = compactions.map{String($0)} ?? "—"
        if english {return "\(number(used)) used, \(number(remaining)) left, compactions \(times)"}
        return "已用 " + number(used) + "   ·   剩余 " + number(remaining) + "   ·   压缩 " + times + " 次"
    }
    func exact(english:Bool)->String {
        let counts = [used,capacity,remaining].map { $0?.formatted() ?? "—" }
        if english {return "Last input: \(counts[0]) / \(counts[1]) tokens, about \(counts[2]) left"}
        return "最近请求输入 \(counts[0]) / \(counts[1]) tokens，预计剩余 \(counts[2])"
    }
}

class AttachedPanel: NSPanel {
    override var canBecomeKey:Bool {false}
    override var canBecomeMain:Bool {false}
    override func accessibilityLabel() -> String? {
        (contentView as? SummaryView)?.english == true ? "Context" : "上下文"
    }

    func configureInput() {
        // Fully transparent pixels in a borderless window can pass events through
        // to the app underneath. Cover blank space between rows as well as text.
        isOpaque=false
        backgroundColor=NSColor.windowBackgroundColor.withAlphaComponent(0.06)
        ignoresMouseEvents=false
        acceptsMouseMovedEvents=true
    }
    override func sendEvent(_ event:NSEvent) {
        // The floating panel never takes key focus. Route its own wheel stream
        // once, independent of which subview (or gap between rows) was hit.
        if event.type == .scrollWheel, let view=contentView as? SummaryView, view.expanded {
            view.forwardToScroller(event)
            return
        }
        super.sendEvent(event)
    }
}

private struct Line {
    var text:String
    var box:CGRect
    var font:NSFont
    var primary:Bool = false
    var align:NSTextAlignment = .left
    var multiline:Bool = false
    func attributes(_ color:NSColor) -> [NSAttributedString.Key:Any] {
        let p=NSMutableParagraphStyle()
        p.lineBreakMode=multiline ? .byWordWrapping : .byTruncatingTail
        p.lineSpacing=multiline ? 3 : 0
        p.alignment=align
        return [.font:font,.foregroundColor:color,.paragraphStyle:p]
    }
    func draw(_ color:NSColor) {
        let options:NSString.DrawingOptions=multiline ? [.usesLineFragmentOrigin,.usesFontLeading]
                                                     : [.usesLineFragmentOrigin,.truncatesLastVisibleLine]
        (text as NSString).draw(with:box,options:options,
                                attributes:attributes(color))
    }
}

// The usage header stays fixed above the clip view.
private final class DetailsDocument:NSView {
    weak var owner:SummaryView?
    override var isFlipped:Bool {true}
    override func acceptsFirstMouse(for event:NSEvent?)->Bool {true}
    override func mouseDown(with event:NSEvent) {owner?.mouseDown(with:event)}
    override func mouseMoved(with event:NSEvent) {owner?.mouseMoved(with:event)}
    override func scrollWheel(with event:NSEvent) {owner?.forwardToScroller(event)}
    override func draw(_ dirtyRect:NSRect) {owner?.drawContent(dirtyRect)}
}

// Always visible on overflow, including on Macs set to hide system scrollbars.
final class ScrollRail:NSView {
    weak var owner:SummaryView?
    private var grab:CGFloat?
    override var isFlipped:Bool {true}
    override func acceptsFirstMouse(for event:NSEvent?)->Bool {true}
    private var track:CGFloat {max(0,bounds.height-6)}
    var thumb:CGRect {
        guard let view=owner,view.maxScroll>0,track>0 else {return .zero}
        let length=min(track,max(25,track*bounds.height/(bounds.height+view.maxScroll)))
        let top=3+(track-length)*min(1,max(0,view.scroll/view.maxScroll))
        return CGRect(x:bounds.width-5,y:top,width:4,height:length)
    }
    override func draw(_ dirtyRect:NSRect) {
        NSColor.labelColor.withAlphaComponent(grab==nil ? 0.32:0.55).setFill()
        NSBezierPath(roundedRect:thumb,xRadius:2,yRadius:2).fill()
    }
    override func mouseDown(with event:NSEvent) {
        let y=convert(event.locationInWindow,from:nil).y
        let bar=thumb
        grab=(bar.minY...bar.maxY).contains(y) ? y-bar.minY : bar.height/2
        mouseDragged(with:event)
        needsDisplay=true
    }
    override func mouseDragged(with event:NSEvent) {
        guard let view=owner,let offset=grab else {return}
        let distance=track-thumb.height
        guard distance>0 else {return}
        let y=convert(event.locationInWindow,from:nil).y
        view.scroll=(y-3-offset)*view.maxScroll/distance
    }
    override func mouseUp(with event:NSEvent) {grab=nil; needsDisplay=true}
    override func scrollWheel(with event:NSEvent) {owner?.forwardToScroller(event)}
}

private struct Node {
    let x,y:CGFloat
    let style:Int  // 0 timeline, 1 task, 2 decision, 3 checked out branch
    var stem:CGFloat?
    var branchFrom:CGPoint?
}

final class SummaryView:NSView, NSViewToolTipOwner {
    override var isFlipped:Bool {true}
    var snapshot:Snapshot?
    var english:Bool = false {
        didSet {
            guard oldValue != english else {return}
            needsLayout=true
            needsDisplay=true
            document.needsDisplay=true
        }
    }
    var expanded=false
    var selection:Int?
    var onChange:(()->Void)?
    var updateState:(()->(version:String, enabled:Bool, status:String))?
    var toggleUpdates:(()->Void)?
    var checkUpdates:(()->Void)?
    static let otherToggle = -3
    static let filesToggle = -4
    static let toolsToggle = -5
    private static let detailIDs=[2:filesToggle,3:toolsToggle,4:otherToggle]
    private let scroller=NSScrollView()
    private let document=DetailsDocument()
    private(set) var activeDetail:Int?
    private var detailButtons:[Int:CGRect]=[:]
    private var detailChevronX:[Int:CGFloat]=[:]
    private var compositionCenters:[CGFloat]=[]
    private var rankingBars:[(box:CGRect,fraction:Double)]=[]
    var otherOpen:Bool {activeDetail==Self.otherToggle}
    var otherRow:CGRect {row(Self.otherToggle)}
    private var nodes:[Node]=[]
    private var pendingAnchor:(index:Int,screenY:CGFloat?)?
    let rail=ScrollRail()
    private(set) var wheelEvents=0
    private var remainder:CGFloat=0
    private var tooltipTag:NSView.ToolTipTag?
    private var tooltipText=""
    private var tooltipBox=CGRect.zero
    var scroll:CGFloat {
        get {scroller.contentView.bounds.origin.y}
        set {
            let target=min(max(0,newValue),maxScroll)
            scroller.contentView.scroll(to:CGPoint(x:0,y:target))
            scroller.reflectScrolledClipView(scroller.contentView)
        }
    }
    override init(frame frameRect:NSRect) {
        super.init(frame:frameRect)
        document.owner=self
        scroller.borderType = .noBorder
        scroller.drawsBackground=false
        scroller.hasHorizontalScroller=false
        scroller.hasVerticalScroller=false
        scroller.verticalLineScroll=26
        scroller.horizontalScrollElasticity = .none
        scroller.verticalScrollElasticity = .none
        scroller.documentView=document
        scroller.isHidden=true
        addSubview(scroller)
        rail.owner=self
        rail.isHidden=true
        addSubview(rail)
        scroller.contentView.postsBoundsChangedNotifications=true
        NotificationCenter.default.addObserver(self,selector:#selector(didScroll),
            name:NSView.boundsDidChangeNotification,object:scroller.contentView)
    }
    required init?(coder:NSCoder) {fatalError("Programmatic view")}
    @objc private func didScroll() {
        rail.needsDisplay=true
        if hot != -2 {hot = -2; document.needsDisplay=true; NSCursor.arrow.set()}
    }
    private var panels:[CGRect]=[]
    private var lines:[Line]=[]
    private var titleLines:[Line]=[]
    private(set) var maxScroll:CGFloat=0
    private var header:CGFloat=90
    private var legendY:CGFloat?
    private func legendSplit(_ width:CGFloat)->CGFloat {
        round(width*(english && width<248 ? 0.54 : 0.51))
    }
    private var chart:CGRect?
    private var compositionBar:CGRect?
    private var compositionRows:[Snapshot.Portion]=[]
    private let compositionRowHeight:CGFloat=21
    private var portionColors:[NSColor] {
        let rgb = dark ? [0xb69bff,0x70baf5,0xf6bf70,0x52cab4,0x8993a3]
                       : [0x906bdd,0x4c92d9,0xe0a141,0x239c89,0xa3acba]
        return rgb.map { value in
            NSColor(srgbRed:CGFloat(value>>16)/255,green:CGFloat((value>>8)&255)/255,
                    blue:CGFloat(value&255)/255,alpha:1)
        }
    }
    private var blue:NSColor {dark ? NSColor(srgbRed:0.52,green:0.69,blue:1,alpha:1) : NSColor(srgbRed:0.29,green:0.47,blue:0.86,alpha:1)}
    private var mint:NSColor {dark ? NSColor(srgbRed:0.35,green:0.80,blue:0.69,alpha:1) : NSColor(srgbRed:0.14,green:0.65,blue:0.54,alpha:1)}
    private var narrow=false
    private var wrap=false
    private var labels:[String] {
        english ? ["Task goals","Files read","Key decisions","Completed work","To do","Git branches"]
                : ["任务目标","已读文件","关键决策","已完成工作","待完成工作","Git 分支"]
    }
    private var empty:[String] {
        english ? ["No tasks yet","No file reads detected","No decisions yet","No completed work yet","No tasks to do","No branches"]
                : ["还没有任务记录","未识别到文件读取记录","还没有明确的决策","尚未记录完成项","暂无已记录的待办","暂无分支"]
    }
    private let symbols = ["scope","doc","arrow.triangle.branch","checkmark.circle","circle.dashed","point.3.connected.trianglepath.dotted"]
    private var hot:Int = -2
    private var tracking:NSTrackingArea?
    private var dark:Bool {effectiveAppearance.bestMatch(from:[.darkAqua,.aqua]) == .darkAqua}
    private var mainColor:NSColor {dark ? .init(white:0.92,alpha:1) : .init(srgbRed:0.096,green:0.104,blue:0.112,alpha:1)}
    private var subColor:NSColor {dark ? .init(white:0.69,alpha:1) : .init(srgbRed:0.412,green:0.425,blue:0.435,alpha:1)}
    private var trackColor:NSColor {dark ? .init(white:0.30,alpha:1) : .init(white:0.875,alpha:1)}
    private var hover:NSColor {NSColor.labelColor.withAlphaComponent(0.055)}
    func reset() {
        expanded=false; selection=nil; activeDetail=nil; scroll=0; hot = -2; pendingAnchor=nil
        remainder=0
        rail.isHidden=true
    }
    override func acceptsFirstMouse(for event:NSEvent?)->Bool {true}
    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        if let old=tracking {removeTrackingArea(old)}
        tracking=NSTrackingArea(rect:.zero,options:[.activeAlways,.inVisibleRect,.mouseMoved,.mouseEnteredAndExited],
                                owner:self,userInfo:nil)
        addTrackingArea(tracking!)
    }
    func hitPoint(_ pt:CGPoint)->Int {
        if pt.y<header {return -1}
        let local=CGPoint(x:pt.x,y:pt.y+scroll)
        if let button=detailButtons.first(where:{$0.value.contains(local)}) {return button.key}
        return panels.firstIndex(where:{$0.contains(local)}) ?? -2
    }
    private func hit(_ e:NSEvent)->Int {hitPoint(convert(e.locationInWindow,from:nil))}
    private var hasUpdateMenu:Bool {updateState != nil && toggleUpdates != nil && checkUpdates != nil}
    override func menu(for event:NSEvent)->NSMenu? {
        let point=convert(event.locationInWindow,from:nil)
        guard bounds.contains(point), point.y<header, hasUpdateMenu, let state=updateState?() else {return nil}
        // Rebuild on demand so a background check or language change is reflected immediately.
        let menu=NSMenu()
        menu.autoenablesItems=false
        let info=[state.version,state.status].filter{!$0.isEmpty}.joined(separator:"  ·  ")
        if !info.isEmpty {
            menu.addItem(withTitle:info,action:nil,keyEquivalent:"").isEnabled=false
            menu.addItem(.separator())
        }
        let automatic=menu.addItem(withTitle:english ? "Automatic updates" : "自动更新",
                                   action:#selector(toggleAutomaticUpdates(_:)),keyEquivalent:"")
        automatic.target=self
        automatic.state=state.enabled ? .on : .off
        menu.addItem(withTitle:english ? "Check for updates…" : "检查更新…",
                     action:#selector(checkForUpdates(_:)),keyEquivalent:"").target=self
        return menu
    }
    @objc private func toggleAutomaticUpdates(_ sender:NSMenuItem) {toggleUpdates?()}
    @objc private func checkForUpdates(_ sender:NSMenuItem) {checkUpdates?()}
    override func mouseEntered(with e:NSEvent){mouseMoved(with:e)}
    override func mouseMoved(with e:NSEvent) {
        let new=hit(e)
        if hot != new {hot=new; needsDisplay=true; document.needsDisplay=true}
        if new != -2 {NSCursor.pointingHand.set()} else {NSCursor.arrow.set()}
    }
    override func mouseExited(with e:NSEvent){
        hot = -2; needsDisplay=true; document.needsDisplay=true; NSCursor.arrow.set()
    }
    func row(_ n:Int)->CGRect {
        if let button=detailButtons[n] {return button}
        return panels.indices.contains(n) ? panels[n] : .zero
    }
    func toggle(_ n:Int) {
        if n == -1 {
            if expanded {reset()} else {expanded=true}
        } else if expanded && (labels.indices.contains(n) || detailButtons[n] != nil) {
            let old=row(n)
            pendingAnchor=(n,old.isEmpty ? nil : old.minY-scroll-header)
            if detailButtons[n] != nil {activeDetail = activeDetail == n ? nil : n}
            else {selection = selection == n ? nil : n}
        } else {return}
        hot = -2
        onChange?()
    }
    override func mouseDown(with e:NSEvent){toggle(hit(e))}
    override func scrollWheel(with e:NSEvent) {
        forwardToScroller(e)
    }
    fileprivate func forwardToScroller(_ e:NSEvent) {
        guard expanded, !scroller.isHidden else {return}
        let dy=e.scrollingDeltaY
        guard dy.isFinite,dy != 0 else {return}
        wheelEvents += 1
        guard maxScroll>0 else {return}
        // Precise events include the trackpad's own momentum deltas. Traditional
        // wheel events report lines. Preserve subpixel deltas on Retina screens.
        let unit:CGFloat=e.hasPreciseScrollingDeltas ? 1 : scroller.verticalLineScroll
        let target=min(max(0,scroll+remainder-dy*unit),maxScroll)
        scroll=target
        remainder=target-scroll
    }
    private func setHint(_ text:String, _ width:CGFloat) {
        let box=CGRect(x:0,y:0,width:width,height:header)
        guard text != tooltipText || box != tooltipBox else {return}
        if let tag=tooltipTag {removeToolTip(tag)}
        tooltipText=text; tooltipBox=box
        tooltipTag=addToolTip(box,owner:self,userData:nil)
    }
    func view(_ view:NSView,stringForToolTip tag:NSView.ToolTipTag,point:NSPoint,
              userData data:UnsafeMutableRawPointer?)->String {tooltipText}

    func layoutFor(_ width:CGFloat,_ available:CGFloat, _ desiredHeight:CGFloat=90) -> CGFloat {
        guard let data = snapshot,available>=32 else {return 0}
        let oldScroll=scroll
        wrap = desiredHeight > 90
        if wrap && available<desiredHeight {return 0}
        narrow = available < desiredHeight
        header = narrow ? 30 : desiredHeight
        lines=[];panels=[];titleLines=[];legendY=nil;chart=nil;maxScroll=0
        compositionBar=nil; detailButtons=[:]; detailChevronX=[:]; compositionCenters=[]; rankingBars=[]; nodes=[]
        if selection==5 && data.git==nil {selection=nil}
        compositionRows=expanded && !narrow && available>=header+50 ? data.portions(english:english) : []
        let detailRows:[Snapshot.Portion]
        switch activeDetail {
        case Self.filesToggle: detailRows=data.fileRows
        case Self.toolsToggle: detailRows=data.toolRows
        case Self.otherToggle: detailRows=data.otherRows(english:english)
        default: detailRows=[]
        }
        let font = NSFont.systemFont(ofSize:13)
        let secondary = NSFont.systemFont(ofSize:12)
        let number = NSFont.monospacedDigitSystemFont(ofSize:13,weight:.regular)
        let left:CGFloat=6, inset:CGFloat=34
        let right=width-9
        let title=english ? "Context" : "上下文"
        let model=data.modelName(english:english)
        let remaining=data.number(data.remaining)
        let leftText=english ? "\(remaining) left" : "剩余 \(remaining)"
        titleLines.append(Line(text:title,box:CGRect(x:left,y:5,width:66,height:21),font:font))
        if narrow {
            titleLines.append(Line(text:data.percent+" · "+leftText,box:CGRect(x:left+60,y:5,width:width-75,height:22),font:secondary,primary:true,align:.right))
        } else {
            let modelLimit = wrap ? 148 : right-76
            let modelX:CGFloat = wrap ? left : right-modelLimit
            let modelY:CGFloat = wrap ? 30 : 5
            titleLines.append(Line(text:model,box:CGRect(x:modelX,y:modelY,width:modelLimit,height:20),
                                   font:secondary,align:wrap ? .left : .right))
            let usedText=data.number(data.used)
            let usedFont=NSFont.monospacedDigitSystemFont(ofSize:wrap ? 13 : 15,weight:.medium)
            let usedWidth=ceil((usedText as NSString).size(withAttributes:[.font:usedFont]).width)+1
            let valueY:CGFloat=wrap ? 53 : 30
            let valueRight:CGFloat=wrap ? 157 : right
            titleLines.append(Line(text:usedText,box:CGRect(x:left,y:valueY,width:usedWidth,height:22),
                                   font:usedFont,primary:true))
            let capacityText = "/ "+data.number(data.capacity)
            let capacityWidth = (capacityText as NSString).size(withAttributes:[.font:secondary]).width
            let capX=left+usedWidth+3
            if capX+capacityWidth<valueRight-45 {
                titleLines.append(Line(text:capacityText,box:CGRect(x:capX,y:valueY+3,width:capacityWidth+2,height:20),font:secondary))
            }
            titleLines.append(Line(text:data.percent,box:CGRect(x:valueRight-57,y:valueY+1,width:57,height:20),font:number,primary:true,align:.right))
            let times = data.compactions.map{String($0)} ?? "—"
            let compact=english ? "\(times) \(data.compactions==1 ? "compaction" : "compactions")" : "压缩 \(times) 次"
            let compactWidth:CGFloat=english ? min(112,right-left-78) : 80
            titleLines.append(Line(text:leftText,box:CGRect(x:left,y:header-23,width:right-left-compactWidth,height:20),font:secondary))
            titleLines.append(Line(text:compact,box:CGRect(x:right-compactWidth,y:header-23,width:compactWidth,height:20),font:secondary,align:.right))
        }
        let comma=english ? ", " : "，"
        let cacheText=(english ? "Cached " : "缓存 ")+data.number(data.cacheCount)
        let inputText=(english ? "New input " : "新输入 ")+data.number(data.freshCount)
        let movement=data.movement(english:english)
        var description=model+comma+title+" "+data.percent+comma+data.counts(english:english)
        if expanded {
            if data.cacheCount != nil {description += comma+cacheText+comma+inputText}
            if !compositionRows.isEmpty {
                description += comma+(english ? "Context breakdown (estimated)" : "上下文组成估算")
                for (i,row) in compositionRows.enumerated() {
                    description += comma+row.name+" "+row.tokens+" tokens"+(english ? ", " : "，占 ")+row.share
                    if let id=Self.detailIDs[i],activeDetail==id {
                        if detailRows.isEmpty {description += comma+emptyDetail(id,row.count)}
                        for part in detailRows {
                            description += comma+part.name+" "+part.tokens+" tokens"
                            description += english ? ", \(part.share) of \(row.name)" : "，占该项 \(part.share)"
                        }
                    }
                }
            }
            if let index=selection, labels.indices.contains(index) {
                description += comma+labels[index]
                for text in data.rows[index] {description += comma+text}
            }
            if let t=data.trend,t.count>1 {
                description += english ? ", Change over the last \(t.count) requests: \(movement)"
                                       : "，最近 \(t.count) 次请求的用量变化 \(movement)"
            }
        }
        setAccessibilityElement(true)
        setAccessibilityLabel(description)
        setAccessibilityRole(.button)
        var tip = data.exact(english:english)
        if data.cacheCount != nil {tip += (english ? ". " : "。")+cacheText+comma+inputText}
        tip += english ? ". Estimated from local session logs." : "。按本地会话记录估算。"
        if !compositionRows.isEmpty {
            if english {
                tip += "\nShares refer to the last input, including cached tokens. Only replies included in that input count."
                tip += "\nFile contents are counted separately when identifiable. Mixed command output counts under Tool calls."
                tip += "\nClick Files read, Tool calls or Other for details. Each share is relative to its category."
            } else {
                tip += "\n各项占最近输入的比例，含缓存。模型回复只计已进入输入的部分。"
                tip += "\n能识别的文件正文单列，混合命令输出计入工具调用。"
                tip += "\n点击读取文件、工具调用或其他查看明细。子项占比按各自分类计算。"
            }
        }
        if hasUpdateMenu {
            tip += english ? "\nRight-click Context to manage updates." : "\n右键点击「上下文」可管理更新。"
        }
        setHint(tip,width)
        if !expanded || narrow || available < header+50 {
            scroller.isHidden=true
            rail.isHidden=true
            return header
        }
        var y=header+2
        if data.cacheCount != nil && width >= 184 {
            legendY=y+8
            let split=legendSplit(width)
            let legendFont=english && width<210 ? NSFont.systemFont(ofSize:11) : secondary
            let shortInput=(english ? "New " : "新增 ")+data.number(data.freshCount)
            let legendInput=width<(english ? 248 : 215) ? shortInput : inputText
            lines.append(Line(text:cacheText,box:CGRect(x:18,y:y,width:split-19,height:20),font:legendFont))
            lines.append(Line(text:legendInput,box:CGRect(x:split+12,y:y,width:right-split-10,height:20),font:legendFont))
            y+=24
        }
        if !compositionRows.isEmpty {
            y+=4
            let heading=NSFont.systemFont(ofSize:12,weight:.medium)
            let digits=NSFont.monospacedDigitSystemFont(ofSize:width<210 ? 11 : 12,weight:.regular)
            let shareWidth:CGFloat=width<210 ? 44 : 53
            let countX:CGFloat=english ? min(125,right-shareWidth-55) : left+74
            let headingText=english ? (width<210 ? "Breakdown" : "Context breakdown") : "上下文组成"
            let unit=english ? "est. tokens" : "估算 · tokens"
            let unitWidth:CGFloat=english ? 67 : 92
            lines.append(Line(text:headingText,box:CGRect(x:left,y:y,width:right-left-unitWidth,height:19),font:heading,primary:true))
            lines.append(Line(text:unit,box:CGRect(x:right-unitWidth,y:y,width:unitWidth,height:19),font:secondary,align:.right))
            compositionBar=CGRect(x:left,y:y+23,width:right-left,height:7)
            y+=38
            for (i,row) in compositionRows.enumerated() {
                // Row positions change when an earlier category is expanded.
                // Use the same geometry for dots, chevrons, scrolling and clicks.
                compositionCenters.append(y+8)
                let labelX=left+12
                let labelWidth=countX-labelX-(Self.detailIDs[i] == nil ? 2 : 14)
                let label=row.label(width:labelWidth,font:secondary)
                if let id=Self.detailIDs[i] {
                    detailButtons[id]=CGRect(x:0,y:y-2,width:width,height:compositionRowHeight)
                    detailChevronX[id]=labelX+ceil((label as NSString).size(withAttributes:[.font:secondary]).width)+7
                }
                lines.append(Line(text:label,box:CGRect(x:labelX,y:y,width:labelWidth,height:19),font:secondary))
                let tokenBox=CGRect(x:countX,y:y,width:right-shareWidth-countX-4,height:19)
                let fits=(row.tokens as NSString).size(withAttributes:[.font:digits]).width<=tokenBox.width
                let countFont=fits ? digits : NSFont.monospacedDigitSystemFont(ofSize:10,weight:.regular)
                lines.append(Line(text:row.tokens,box:tokenBox,font:countFont,primary:true,align:.right))
                lines.append(Line(text:row.share,box:CGRect(x:right-shareWidth,y:y,width:shareWidth,height:19),
                                  font:digits,align:.right))
                y+=compositionRowHeight
                if let id=Self.detailIDs[i],activeDetail==id {
                    if detailRows.isEmpty {
                        y=paragraph(emptyDetail(id,row.count),x:19,y:y+3,right:right,small:true)+6
                    } else if id==Self.otherToggle {
                        y=layoutOther(data,detailRows,y,right)
                    } else {
                        y=layoutRanking(detailRows,files:id==Self.filesToggle,start:y,right:right)
                    }
                }
            }
            y+=6
        }
        if let values=data.trend, values.count>=2 {
            let count=values.count
            let trendLabel=english ? "Last \(count) requests" : "最近 \(count) 次请求"
            lines.append(Line(text:trendLabel,box:CGRect(x:left,y:y+3,width:right-left-65,height:20),font:secondary))
            lines.append(Line(text:movement,box:CGRect(x:right-65,y:y+3,width:65,height:20),font:secondary,align:.right))
            chart=CGRect(x:left+2,y:y+28,width:right-left-4,height:30)
            y+=71
        }
        let groups=data.rows
        for (i,label) in labels.enumerated() {
            if groups[i].isEmpty && selection != i && !(i==5 && data.git != nil) {
                panels.append(.zero)
                continue
            }
            panels.append(CGRect(x:0,y:y,width:width,height:30))
            let value = i==5 ? data.git?.current ?? "" : String(groups[i].count)
            let cap = i==5 ? max(44,right-inset-(english ? 102 : 80)) : (english ? 24 : 36)
            lines.append(Line(text:label,box:CGRect(x:inset,y:y+6,width:right-inset-20-cap,height:22),font:font,primary:true))
            lines.append(Line(text:value,box:CGRect(x:right-16-cap,y:y+7,width:cap,height:22),font:secondary,align:.right))
            y+=30
            if selection == i {
                let items=groups[i].isEmpty ? [empty[i]] : groups[i]
                switch i {
                case 0,3:
                    let history = i==0 ? data.timeline?.goals : data.timeline?.done
                    y=layoutTimeline(history ?? items.map{Snapshot.Entry(text:$0,at:"")},y,right)
                case 2:
                    y=layoutDecisions(data.timeline?.decisions ?? items.map{Snapshot.Entry(text:$0,at:"")},y,right)
                case 5:
                    if let repo=data.git {y=layoutGit(repo,y,right)}
                default:
                    for item in items {y=paragraph(item,x:inset,y:y,right:right)+6}
                }
                y+=4
            }
        }
        y+=4
        let h=min(y,available)
        maxScroll=max(0,y-h)
        var target=oldScroll
        if let anchor=pendingAnchor {
            let rect=row(anchor.index)
            if !rect.isEmpty {
                if let offset=anchor.screenY {target=rect.minY-header-offset}
                let opened=detailButtons[anchor.index] != nil ? activeDetail==anchor.index : selection==anchor.index
                let reveal=opened ? min(85,(h-header)*0.52) : 0
                target=min(rect.minY-header,max(target,rect.maxY+reveal-h))
            }
            pendingAnchor=nil
        }
        let box=CGRect(x:0,y:header,width:width,height:h-header)
        if scroller.frame != box {scroller.frame=box}
        let size=CGSize(width:scroller.contentSize.width,height:y-header)
        if document.frame.size != size {document.setFrameSize(size)}
        scroller.isHidden=false
        if abs(scroll-target)>0.01 || scroll>maxScroll {scroll=target}
        rail.frame=CGRect(x:width-9,y:header,width:9,height:h-header)
        rail.isHidden=maxScroll<=0
        rail.needsDisplay=true
        document.needsDisplay=true
        return h
    }
    override func accessibilityPerformPress()->Bool { toggle(-1);return true }
    private func icon(_ name:String, x:CGFloat, y:CGFloat,size:CGFloat) {
        let config = NSImage.SymbolConfiguration(pointSize:size,weight:.regular)
            .applying(NSImage.SymbolConfiguration(hierarchicalColor:subColor))
        guard let image = NSImage(systemSymbolName:name,accessibilityDescription:nil)?.withSymbolConfiguration(config) else {return}
        let r=CGRect(x:round(x-image.size.width/2),y:round(y-image.size.height/2),width:image.size.width,height:image.size.height)
        image.draw(in:r,from:.zero,operation:.sourceOver,fraction:1,respectFlipped:true,hints:nil)
    }
    private func pill(_ rect:CGRect) {
        hover.setFill()
        NSBezierPath(roundedRect:rect,xRadius:7,yRadius:7).fill()
    }
    override func draw(_ dirtyRect:NSRect) {
        guard let data=snapshot else{return}
        if hot == -1 {pill(CGRect(x:0,y:0,width:bounds.width,height:27))}
        for l in titleLines { l.draw(l.primary ? mainColor : subColor) }
        if narrow {return}
        if bounds.height>header || hot == -1 || !expanded {
            icon(expanded ? "chevron.down":"chevron.right",x:59,y:14,size:10)
        }
        let band=CGRect(x:6,y:header-36,width:bounds.width-12,height:5)
        NSGraphicsContext.saveGraphicsState()
        let outline=NSBezierPath(roundedRect:band,xRadius:2.5,yRadius:2.5)
        outline.addClip(); trackColor.setFill();outline.fill()
        if let ratio=data.ratio,ratio>0,let capacity=data.capacity {
            let first = data.cacheCount.map { min(1,Double($0)/Double(capacity)) } ?? ratio
            let split = band.width*first
            blue.setFill()
            CGRect(x:band.minX,y:band.minY,width:split,height:band.height).fill()
            if ratio>first {
                mint.setFill()
                CGRect(x:band.minX+split,y:band.minY,width:band.width*(ratio-first),height:band.height).fill()
            }
        }
        NSGraphicsContext.restoreGraphicsState()
    }

    fileprivate func drawContent(_ dirtyRect:CGRect) {
        guard let data=snapshot,expanded else {return}
        let visible=dirtyRect.offsetBy(dx:0,dy:header)
        NSGraphicsContext.saveGraphicsState()
        let shift=NSAffineTransform()
        shift.translateX(by:0,yBy:-header)
        shift.concat()
        if let button=detailButtons[hot] {pill(button)}
        if let cy=legendY {
            for (x,color) in [(CGFloat(6),blue),(legendSplit(bounds.width),mint)] {
                color.setFill()
                NSBezierPath(roundedRect:CGRect(x:x,y:cy-3,width:6,height:6),xRadius:1.6,yRadius:1.6).fill()
            }
        }
        if let bar=compositionBar {
            let colors=portionColors
            NSGraphicsContext.saveGraphicsState()
            NSBezierPath(roundedRect:bar,xRadius:bar.height/2,yRadius:bar.height/2).addClip()
            var x=bar.minX
            for (index,row) in compositionRows.enumerated() {
                colors[index].setFill()
                let segmentWidth=bar.width*row.fraction
                CGRect(x:x,y:bar.minY,width:segmentWidth,height:bar.height).fill()
                x+=segmentWidth
            }
            NSGraphicsContext.restoreGraphicsState()
            for index in compositionRows.indices {
                let cy=compositionCenters[index]
                colors[index].setFill()
                NSBezierPath(roundedRect:CGRect(x:bar.minX,y:cy-3,width:6,height:6),xRadius:1.6,yRadius:1.6).fill()
            }
        }
        if let box=chart, let values=data.trend, values.count>=2 {
            let low=Double(values.min() ?? 0)
            let high=Double(values.max() ?? 0)
            // Keep small changes in perspective. Labels give the actual net change.
            let span=max(1000,high-low,high*0.05)
            let base=(high+low-span)*0.5
            let curve=NSBezierPath()
            curve.lineWidth=1.5;curve.lineJoinStyle = .round;curve.lineCapStyle = .round
            for (i,n) in values.enumerated() {
                let pt=CGPoint(x:box.minX+box.width*CGFloat(i)/CGFloat(values.count-1),
                               y:box.maxY-box.height*(Double(n)-base)/span)
                if i==0 {curve.move(to:pt)} else {curve.line(to:pt)}
            }
            let end=curve.currentPoint
            let area=curve.copy() as! NSBezierPath
            area.line(to:CGPoint(x:box.maxX,y:box.maxY+3))
            area.line(to:CGPoint(x:box.minX,y:box.maxY+3));area.close()
            blue.withAlphaComponent(0.085).setFill();area.fill()
            blue.setStroke();curve.stroke()
            blue.setFill();NSBezierPath(ovalIn:CGRect(x:end.x-2,y:end.y-2,width:4,height:4)).fill()
        }
        for (id,rect) in detailButtons where rect.intersects(visible) {
            if let x=detailChevronX[id] {
                icon(activeDetail==id ? "chevron.down":"chevron.right",x:x,y:rect.midY,size:9)
            }
        }
        if !rankingBars.isEmpty {
            let color=portionColors[activeDetail==Self.filesToggle ? 2:3]
            for (box,fraction) in rankingBars where box.intersects(visible) {
                trackColor.withAlphaComponent(0.65).setFill()
                NSBezierPath(roundedRect:box,xRadius:1.5,yRadius:1.5).fill()
                var fill=box
                fill.size.width=max(1,box.width*fraction)
                color.setFill()
                NSBezierPath(roundedRect:fill,xRadius:1.5,yRadius:1.5).fill()
            }
        }
        drawNodes(visible)
        for (i,row) in panels.enumerated() where row.intersects(visible) && !row.isEmpty {
            if hot==i {pill(row)}
            icon(symbols[i],x:14,y:row.midY,size:13)
            icon(selection==i ? "chevron.down":"chevron.right",x:bounds.width-12,y:row.midY,size:10)
        }
        for line in lines where line.box.intersects(visible) {
            line.draw(line.primary ? mainColor : subColor)
        }
        NSGraphicsContext.restoreGraphicsState()
    }
}

private extension SummaryView {
    func paragraph(_ text:String,x:CGFloat,y:CGFloat,right:CGFloat,primary:Bool=false,small:Bool=false)->CGFloat {
        var line=Line(text:text,box:CGRect(x:x,y:y,width:max(25,right-x),height:20),
                      font:.systemFont(ofSize:small ? 11:12),primary:primary,multiline:true)
        let size=(text as NSString).boundingRect(with:NSSize(width:line.box.width,height:3000),
            options:[.usesLineFragmentOrigin,.usesFontLeading],attributes:line.attributes(subColor))
        line.box.size.height=max(17,ceil(size.height)+2)
        lines.append(line)
        return y+line.box.height
    }
    func emptyDetail(_ id:Int,_ total:Int)->String {
        if english {
            if total>0 {return "No verifiable breakdown for this input."}
            if id==Self.filesToggle {return "No file contents detected in this input."}
            if id==Self.toolsToggle {return "No tool calls in this input."}
            return "No other tokens in this input."
        }
        if total>0 {return "本次输入暂无可核对的明细。"}
        if id==Self.filesToggle {return "本次输入没有可识别的文件正文。"}
        if id==Self.toolsToggle {return "本次输入没有工具调用记录。"}
        return "本次输入没有其他用量。"
    }
    func layoutRanking(_ rows:[Snapshot.Portion],files:Bool,start:CGFloat,right:CGFloat)->CGFloat {
        let x:CGFloat=19
        let font=NSFont.systemFont(ofSize:11)
        let digits=NSFont.monospacedDigitSystemFont(ofSize:11,weight:.regular)
        let shareWidth:CGFloat=right<210 ? 43 : 52
        let tokenWidth=max(36,ceil((rows[0].tokens as NSString).size(withAttributes:[.font:digits]).width)+2)
        let tokenX=right-shareWidth-tokenWidth-4
        let nameRight=tokenX-6
        // If names would fragment into short snippets, give each one the whole
        // line and keep its two values aligned on the line immediately below.
        let stacked=rows.contains { ($0.name as NSString).size(withAttributes:[.font:font]).width > nameRight-x }
        var y=start+3
        let heading=english ? (files ? "File" : "Tool") : (files ? "文件明细" : "工具明细")
        let share=english ? "Share" : (files ? "占文件" : "占工具")
        lines.append(Line(text:heading,box:CGRect(x:x,y:y,width:nameRight-x,height:17),font:font))
        lines.append(Line(text:"tokens",box:CGRect(x:tokenX,y:y,width:tokenWidth,height:17),font:font,align:.right))
        lines.append(Line(text:share,box:CGRect(x:right-shareWidth,y:y,width:shareWidth,height:17),font:font,align:.right))
        y+=20
        for row in rows {
            let bottom=paragraph(row.name,x:x,y:y,right:stacked ? right : nameRight,small:true)
            if stacked {
                y=bottom
                rankingBars.append((CGRect(x:x,y:y+5,width:nameRight-x-5,height:3),row.fraction))
            }
            lines.append(Line(text:row.tokens,box:CGRect(x:tokenX,y:y,width:tokenWidth,height:18),
                              font:digits,primary:true,align:.right))
            lines.append(Line(text:row.share,box:CGRect(x:right-shareWidth,y:y,width:shareWidth,height:18),
                              font:digits,align:.right))
            y=stacked ? y+23 : bottom+5
        }
        return y+4
    }
    func layoutOther(_ data:Snapshot,_ rows:[Snapshot.Portion],_ start:CGFloat,_ right:CGFloat)->CGFloat {
        var y=start+3
        let small=NSFont.systemFont(ofSize:11)
        let digits=NSFont.monospacedDigitSystemFont(ofSize:11,weight:.regular)
        let x:CGFloat=19
        let share:CGFloat=right<210 ? 42 : 54
        let tokenWidth:CGFloat=right<210 ? 54 : 68
        lines.append(Line(text:english ? "Other details" : "其他明细",box:CGRect(x:x,y:y,width:92,height:17),font:small))
        lines.append(Line(text:english ? "Share" : "占其他",box:CGRect(x:right-50,y:y,width:50,height:17),font:small,align:.right))
        y+=19
        for row in rows {
            let available=right-x-share-tokenWidth-3
            let font=NSFont.systemFont(ofSize:available<70 ? 10.5:11.5)
            let name=row.label(width:available,font:font)
            lines.append(Line(text:name,box:CGRect(x:x,y:y,width:available,height:18),font:font))
            lines.append(Line(text:row.tokens,box:CGRect(x:right-share-tokenWidth-2,y:y,width:tokenWidth,height:18),
                              font:digits,primary:true,align:.right))
            lines.append(Line(text:row.share,box:CGRect(x:right-share,y:y,width:share,height:18),font:digits,align:.right))
            y+=20
        }
        let flags=data.otherFlags ?? []
        if flags.contains("adjusted") {
            let note=english ? "Estimates were scaled down to match the total." : "估算合计偏高，已按比例调整。"
            y=paragraph(note,x:x,y:y+2,right:right,small:true)
        } else if data.otherParts?["unknown"] != nil {
            let sources=[("images","图片","images"),("compacted","压缩摘要","compaction summaries")]
                .filter{flags.contains($0.0)}.map{english ? $0.2 : $0.1}
            let note:String
            if english {
                note=sources.isEmpty ? "Unclassified tokens include formatting overhead and estimation errors." :
                    "Unclassified tokens include \(sources.joined(separator:" and ")), which have no separate count."
            } else {
                note=sources.isEmpty ? "未细分含格式开销和估算误差。" :
                    sources.joined(separator:"、")+"等没有独立计数，计入未细分。"
            }
            y=paragraph(note,x:x,y:y+2,right:right,small:true)
        }
        return y+3
    }

    static let preciseTime:ISO8601DateFormatter = {
        let f=ISO8601DateFormatter()
        f.formatOptions=[.withInternetDateTime,.withFractionalSeconds]
        return f
    }()
    static let plainTime=ISO8601DateFormatter()
    static let localTime:DateFormatter = {
        let f=DateFormatter()
        f.locale=Locale(identifier:"zh_CN")
        f.dateFormat="MM/dd  HH:mm"
        f.timeZone = .autoupdatingCurrent
        return f
    }()
    func stamp(_ at:String)->String {
        guard !at.isEmpty,let time=Self.preciseTime.date(from:at) ?? Self.plainTime.date(from:at) else {return ""}
        return Self.localTime.string(from:time)
    }
    func metadata(_ text:String,_ x:CGFloat,_ y:CGFloat,_ right:CGFloat) {
        lines.append(Line(text:text,box:CGRect(x:x,y:y,width:right-x,height:18),
                          font:.monospacedDigitSystemFont(ofSize:11,weight:.regular)))
    }
    func layoutTimeline(_ items:[Snapshot.Entry],_ start:CGFloat,_ right:CGFloat)->CGFloat {
        var y=start+5
        var previous:Int?
        for (i,item) in items.enumerated() {
            let cy=y+6.5
            if let j=previous {nodes[j].stem=cy}
            previous=nodes.count
            nodes.append(Node(x:15,y:cy,style:0))
            let date=stamp(item.at)
            let order=String(format:"%02d",i+1)
            metadata(order+(date.isEmpty ? "" : "    "+date),32,y,right)
            y=paragraph(item.text,x:32,y:y+17,right:right,primary:true)+10
        }
        return y
    }
    func layoutDecisions(_ items:[Snapshot.Entry],_ start:CGFloat,_ right:CGFloat)->CGFloat {
        var y=start+5
        var lastParent:String?
        var previousRoot:Int?
        var lastChild:Int?
        for item in items {
            let parent=item.parent ?? ""
            if parent != lastParent {
                if lastParent != nil {y+=4}
                if let j=previousRoot {nodes[j].stem=y+7}
                previousRoot=nodes.count
                nodes.append(Node(x:14,y:y+7,style:1))
                y=paragraph(parent.isEmpty ? (english ? "Current task" : "当前任务") : parent,x:30,y:y,right:right,primary:true)+6
                lastChild=nil
                lastParent=parent
            }
            let cy=y+7
            var branch:CGPoint?
            if let j=lastChild {nodes[j].stem=cy}
            else if let j=previousRoot {branch=CGPoint(x:nodes[j].x,y:nodes[j].y)}
            lastChild=nodes.count
            nodes.append(Node(x:30,y:cy,style:2,branchFrom:branch))
            let date=stamp(item.at)
            if !date.isEmpty {metadata(date,44,y,right); y+=17}
            y=paragraph(item.text,x:44,y:y,right:right)+9
        }
        return y
    }

    func layoutGit(_ repo:Snapshot.Repository,_ start:CGFloat,_ right:CGFloat)->CGFloat {
        var y=paragraph(repo.host+" · "+repo.repo,x:15,y:start+3,right:right,primary:true)+7
        if !repo.branches.contains(where:{$0.current}) {
            y=paragraph(repo.current,x:15,y:y,right:right)+5
        }
        for entry in repo.branches {
            nodes.append(Node(x:15,y:y+7,style:entry.current ? 3:0))
            let note=english ? (entry.current ? "Current" : (entry.remote ? "Remote" : "Local"))
                             : (entry.current ? "当前" : (entry.remote ? "远端" : "本地"))
            let tagWidth:CGFloat=english ? 46 : 33
            lines.append(Line(text:note,box:CGRect(x:right-tagWidth,y:y,width:tagWidth,height:18),font:.systemFont(ofSize:11),align:.right))
            y=paragraph(entry.name,x:30,y:y,right:right-tagWidth-5,primary:entry.current)+6
        }
        if repo.total>repo.branches.count {
            let more=repo.total-repo.branches.count
            let note=english ? "\(more) more \(more==1 ? "branch" : "branches")" : "另有 \(more) 个分支"
            y=paragraph(note,x:30,y:y,right:right,small:true)+2
        }
        return y
    }
    func drawNodes(_ visible:CGRect) {
        for node in nodes {
            let end=node.stem ?? node.y
            let start=node.branchFrom?.y ?? node.y
            if end<visible.minY-6 || start>visible.maxY+6 {continue}
            let shade=node.style==2 || node.style==3 ? mint : blue
            let line=NSBezierPath()
            line.lineWidth=1.35
            if let from=node.branchFrom {
                let cy=node.y
                line.move(to:from)
                line.line(to:CGPoint(x:from.x,y:cy-18))
                line.curve(to:CGPoint(x:node.x,y:cy),
                           controlPoint1:CGPoint(x:from.x,y:cy-5),controlPoint2:CGPoint(x:node.x,y:cy-12))
            }
            if let next=node.stem {
                line.move(to:CGPoint(x:node.x,y:node.y))
                line.line(to:CGPoint(x:node.x,y:next))
            }
            shade.withAlphaComponent(node.style==2 ? 0.58:0.32).setStroke()
            line.stroke()
        }
        for node in nodes where node.y>=visible.minY-6 && node.y<=visible.maxY+6 {
            let radius:CGFloat = node.style==1 || node.style==3 ? 4:3
            let shade=node.style==2 || node.style==3 ? mint : blue
            shade.setFill()
            NSBezierPath(ovalIn:CGRect(x:node.x-radius,y:node.y-radius,width:radius*2,height:radius*2)).fill()
        }
    }
}
