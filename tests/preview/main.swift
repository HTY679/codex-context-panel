import AppKit
let app=NSApplication.shared
app.setActivationPolicy(.prohibited)
let input=FileHandle.standardInput.readDataToEndOfFile()
let data=try JSONDecoder().decode(Snapshot.self,from:input)
func render(_ width:CGFloat,_ desired:CGFloat,_ expanded:Bool,_ dark:Bool,_ name:String,_ detail:Int?=nil,_ height:CGFloat=620) throws {
    let view=SummaryView(frame:.zero)
    view.english=name.hasSuffix("-en")
    view.appearance=NSAppearance(named:dark ? .darkAqua : .aqua)
    view.snapshot=data
    view.expanded=expanded
    if let i=detail,i>=0 {
        // Display fictional entries only in explicitly labelled examples.
        let at="2026-12-19T14:00:00Z", after="2026-12-19T14:07:00Z", later="2026-12-19T14:18:00Z"
        let first="查看上下文组成", second="改进长列表的滚动体验"
        view.snapshot?.timeline = .init(
            goals:[.init(text:first,at:at),.init(text:second,at:after),.init(text:"展示关联仓库的分支",at:later)],
            done:[.init(text:"接入本地用量记录",at:at),.init(text:"加入「其他」明细",at:after),.init(text:"验证滚动时保持当前位置",at:later)],
            decisions:[.init(text:"沿用摘要里的紧凑布局",at:at,parent:first),
                       .init(text:"工具定义与实际调用分开统计",at:after,parent:first),
                       .init(text:"使用 macOS 原生滚动视图",at:later,parent:second)])
        view.snapshot?.git = .init(repo:"example-project",host:"GitHub",current:"main",branches:[
            .init(name:"main",current:true,remote:false),.init(name:"codex/summary",current:false,remote:false),
            .init(name:"release/v1",current:false,remote:true)],total:3)
    }
    var h=view.layoutFor(width,height,desired)
    if let i=detail {
        view.toggle(i)
        h=view.layoutFor(width,height,desired)
        if i>=0 {view.scroll=max(0,view.row(i).minY-desired)}
    }
    view.frame=CGRect(x:0,y:0,width:width,height:h)
    let size=NSSize(width:width+28,height:h+24)
    let image=NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:Int(size.width)*2,pixelsHigh:Int(size.height)*2,bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0)!
    image.size=size
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current=NSGraphicsContext(bitmapImageRep:image)
    NSColor(white:dark ? 0.115 : 1,alpha:1).setFill()
    NSBezierPath(rect:CGRect(origin:.zero,size:size)).fill()
    let transform=NSAffineTransform()
    transform.translateX(by:14,yBy:size.height-12)
    transform.scaleX(by:1,yBy:-1)
    transform.concat()
    let ctx=NSGraphicsContext(cgContext:NSGraphicsContext.current!.cgContext,flipped:true)
    NSGraphicsContext.current=ctx
    view.effectiveAppearance.performAsCurrentDrawingAppearance {
        view.draw(view.bounds)
        if let scroller=view.subviews.first as? NSScrollView, !scroller.isHidden, let doc=scroller.documentView {
            NSBezierPath(rect:scroller.frame).addClip()
            let move=NSAffineTransform()
            move.translateX(by:0,yBy:scroller.frame.minY-view.scroll)
            move.concat()
            doc.draw(scroller.contentView.bounds)
        }
    }
    NSGraphicsContext.restoreGraphicsState()
    try image.representation(using:.png,properties:[:])!.write(to:URL(fileURLWithPath:"output/summary/"+name+".png"))
}
try render(271,90,false,false,"简版")
try render(271,90,true,false,"趋势展开")
try render(271,126,true,true,"深色避让")
try render(202,90,true,false,"窄栏")

try render(271,90,true,false,"其他明细",SummaryView.otherToggle,681)
try render(202,90,true,true,"窄栏明细",SummaryView.otherToggle,542)
try render(271,90,true,false,"目标时间线示例",0,342)
try render(271,90,true,false,"决策树示例",2,398)
try render(271,90,true,true,"完成时间线示例",3,318)
try render(271,90,true,false,"分支示例",5,258)
try render(271,90,true,false,"读取文件排行",SummaryView.filesToggle,940)
try render(271,90,true,false,"工具调用排行",SummaryView.toolsToggle,940)
try render(202,90,true,true,"窄栏工具排行",SummaryView.toolsToggle,724)
try render(271,90,true,false,"mac-files-en",SummaryView.filesToggle,940)
try render(271,90,true,false,"mac-tools-en",SummaryView.toolsToggle,940)
try render(271,90,true,false,"mac-other-en",SummaryView.otherToggle,681)
try render(202,90,true,true,"mac-narrow-en",SummaryView.toolsToggle,724)
