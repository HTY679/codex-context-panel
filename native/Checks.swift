import AppKit
func runTests() {
    var recovery=InterfaceRecovery()
    precondition(recovery.needsRequest(at:0))
    for i in 1...39 {precondition(!recovery.needsRequest(at:Double(i)/10))}
    precondition(recovery.needsRequest(at:4))
    precondition(!recovery.needsRequest(at:11.9) && recovery.needsRequest(at:12))
    precondition(recovery.needsRequest(at:28) && recovery.needsRequest(at:60))
    precondition(!recovery.needsRequest(at:119) && recovery.needsRequest(at:120))
    recovery.ready()
    precondition(recovery.needsRequest(at:121) && recovery.needsRequest(at:125))
    precondition(SummaryLanguage.english(" Summary\n")==true)
    precondition(SummaryLanguage.english("摘要")==false)
    precondition(SummaryLanguage.labelKeys("AXButton").contains("AXTitle"))
    precondition(SummaryLanguage.english("更改")==false && SummaryLanguage.english("Changes")==true)
    precondition(SummaryLanguage.labelKeys("AXTextArea").isEmpty)
    precondition(SummaryLanguage.labelKeys("AXStaticText").contains("AXValue"))
    precondition(SummaryLanguage.english("來源")==false)
    precondition(SummaryLanguage.english("Subagents")==true)
    precondition(SummaryLanguage.english("Explain the Summary")==nil)
    let win=CGRect(x:0,y:33,width:1470,height:923)
    let area=CGRect(x:1170,y:79,width:300,height:877)
    let anchor=Anchor(CGRect(x:1171,y:79,width:299,height:256),area,win)!
    var englishAnchor=anchor
    englishAnchor.headingEnglish=true
    precondition(englishAnchor.english && englishAnchor != anchor)
    englishAnchor.headingEnglish=false
    precondition(!englishAnchor.english)
    let rect=anchor.screenFrame(height:82,mainHeight:956)
    precondition(rect.minX==1185 && rect.maxY==615 && rect.width==271)
    precondition(Anchor(CGRect(x:1171,y:79,width:299,height:850),area,win)==nil)
    precondition(Anchor(CGRect(x:100,y:79,width:299,height:250),area,win)==nil)
    let view=SummaryView(frame:.zero)
    let sample=Snapshot(serial:1,used:108400,capacity:258400,compactions:0,model:"gpt-6.3-astra",cached:100000,trend:[78500,85200,108400],goals:["任务内容"],files:["示例.txt"])
    precondition(sample.percent=="42.0%" && sample.remaining==150000)
    precondition(sample.freshCount==8400 && sample.movement=="+29.9K")
    let legacy=try! JSONDecoder().decode(Snapshot.self,from:Data(#"{"serial":1,"used":123}"#.utf8))
    precondition(legacy.portions.isEmpty)
    var detailed=sample
    detailed.composition=["user":1,"assistant":1234,"files":6754,"tools":100411,"other":0]
    let rows=detailed.portions
    precondition(rows.map(\.name)==["用户消息","模型回复","读取文件","工具调用","其他"])
    precondition(rows.map(\.tokens)==["1","1,234","6,754","100,411","0"])
    precondition(rows.map(\.share)==["<0.1%","1.1%","6.2%","92.6%","0%"])
    var invalid=detailed
    invalid.composition?["other"]=1
    precondition(invalid.portions.isEmpty)
    invalid.composition?["other"]=nil
    precondition(invalid.portions.isEmpty)
    invalid.composition?["other"] = -1
    precondition(invalid.portions.isEmpty)
    var empty=sample
    empty.cached=108401
    empty.trend=[108400,31000]
    precondition(empty.freshCount==nil && empty.movement=="−77.4K")
    view.snapshot=sample
    precondition(view.layoutFor(271,300)==90)
    precondition(view.layoutFor(271,51)==30)
    precondition(view.layoutFor(271,18)==0)
    var petAnchor=anchor
    petAnchor.pet=CGRect(x:1362,y:324,width:80,height:87)
    precondition(petAnchor.wrapRight && petAnchor.headerHeight==126)
    precondition(view.layoutFor(271,300,petAnchor.headerHeight)==126)
    petAnchor.pet=CGRect(x:1220,y:324,width:80,height:87)
    precondition(!petAnchor.wrapRight && petAnchor.startY>petAnchor.pet.maxY)
    view.toggle(-1)
    precondition(view.expanded && view.layoutFor(271,400)>200)
    view.toggle(0)
    precondition(view.selection==0 && view.layoutFor(271,250)==250)
    view.toggle(-1)
    precondition(!view.expanded && view.selection==nil)
    view.snapshot=detailed
    precondition(view.layoutFor(202,620)==90)
    precondition(view.accessibilityLabel()?.contains("上下文组成")==false)
    view.toggle(-1)
    let height=view.layoutFor(202,620)
    precondition(height>360 && view.accessibilityLabel()?.contains("工具调用 100,411 tokens，占 92.6%")==true)
    precondition(view.layoutFor(271,620,126)==height+36)
    view.toggle(0)
    precondition(view.layoutFor(202,250)==250 && view.scroll>0)
    view.toggle(-1)
    precondition(view.layoutFor(202,620)==90 && view.scroll==0)
    detailed.composition=["user":1,"assistant":1234,"files":6754,"tools":100011,"other":400]
    detailed.otherParts=["skills":120,"memory":200,"unknown":80]
    detailed.otherFlags=["images","compacted"]
    precondition(detailed.otherRows.map{$0.share}==["30.0%","50.0%","20.0%"])
    var mismatch=detailed
    mismatch.otherParts?["unknown"]=79
    precondition(mismatch.otherRows.isEmpty)
    let task=Snapshot.Entry(text:"检查布局",at:"2026-12-19T12:13:14.100Z")
    detailed.timeline=Snapshot.Timeline(goals:[task,task],done:[task],decisions:[
        .init(text:"保留顶部用量条",at:task.at,parent:task.text),
        .init(text:"使用原生滚动视图",at:task.at,parent:task.text)])
    let fixture=AttachedPanel(contentRect:CGRect(x:0,y:0,width:271,height:306),styleMask:[.borderless,.nonactivatingPanel],
                        backing:.buffered,defer:false)
    fixture.configureInput()
    precondition(!fixture.ignoresMouseEvents && fixture.backgroundColor.alphaComponent>0)
    fixture.contentView=view
    view.snapshot=detailed
    view.toggle(-1)
    precondition(view.layoutFor(271,306)==306 && view.maxScroll>0 && view.row(5).isEmpty)
    let nativeScroll=view.subviews.first as! NSScrollView
    precondition(!view.rail.isHidden && !nativeScroll.isHidden)
    precondition(nativeScroll.documentView!.isFlipped && nativeScroll.frame.minY==90)
    let wheel=CGEvent(scrollWheelEvent2Source:nil,units:.pixel,wheelCount:1,wheel1:-55,wheel2:0,wheel3:0)!
    fixture.sendEvent(NSEvent(cgEvent:wheel)!)
    precondition(view.scroll==55 && view.wheelEvents==1)
    let up=CGEvent(scrollWheelEvent2Source:nil,units:.line,wheelCount:1,wheel1:1,wheel2:0,wheel3:0)!
    fixture.sendEvent(NSEvent(cgEvent:up)!)
    precondition(view.scroll<55 && view.wheelEvents==2)
    // Exercise the fallback drag path separately from both wheel sources.
    func railEvent(_ type:NSEvent.EventType,_ y:CGFloat)->NSEvent {
        let p=view.rail.convert(CGPoint(x:5,y:y),to:nil)
        return NSEvent.mouseEvent(with:type,location:p,modifierFlags:[],timestamp:0,
            windowNumber:fixture.windowNumber,context:nil,eventNumber:1,clickCount:1,pressure:1)!
    }
    let down=railEvent(.leftMouseDown,view.rail.thumb.midY)
    precondition(view.hitTest(view.superview!.convert(down.locationInWindow,from:nil))===view.rail)
    view.rail.mouseDown(with:down)
    view.rail.mouseDragged(with:railEvent(.leftMouseDragged,view.rail.bounds.maxY))
    precondition(view.scroll==view.maxScroll)
    view.rail.mouseDragged(with:railEvent(.leftMouseDragged,0))
    view.rail.mouseUp(with:railEvent(.leftMouseUp,0))
    precondition(view.scroll==0)
    view.scroll=65
    let before=view.scroll
    let oldLimit=view.maxScroll
    precondition(view.layoutFor(271,306)==306 && view.scroll==before)
    func rightClick(_ y:CGFloat)->NSEvent {
        NSEvent.mouseEvent(with:.rightMouseDown,location:view.convert(CGPoint(x:25,y:y),to:nil),
            modifierFlags:[],timestamp:0,windowNumber:fixture.windowNumber,context:nil,
            eventNumber:1,clickCount:1,pressure:1)!
    }
    precondition(view.menu(for:rightClick(14))==nil)
    var automatic=true, checks=0
    view.updateState={("v1.5.0",automatic,"OK")}
    view.toggleUpdates={automatic.toggle()}
    view.checkUpdates={checks+=1}
    precondition(view.menu(for:rightClick(100))==nil)
    let zhMenu=view.menu(for:rightClick(14))!
    precondition(!zhMenu.items[0].isEnabled && zhMenu.items[0].title.contains("v1.5.0"))
    precondition(zhMenu.items[2].title=="自动更新" && zhMenu.items[2].state == .on)
    precondition(zhMenu.items[3].title=="检查更新…")
    zhMenu.performActionForItem(at:2)
    view.english=true
    let enMenu=view.menu(for:rightClick(14))!
    precondition(enMenu.items[2].title=="Automatic updates" && enMenu.items[2].state == .off)
    precondition(enMenu.items[3].title=="Check for updates…")
    enMenu.performActionForItem(at:3)
    precondition(checks==1 && !automatic && view.expanded && view.scroll==before)
    view.english=false
    let point=CGPoint(x:51,y:view.otherRow.midY-view.scroll)
    precondition(view.hitPoint(point)==SummaryView.otherToggle)
    let receiver=view.hitTest(view.convert(point,to:view.superview))
    precondition(receiver===nativeScroll.documentView)
    let click=NSEvent.mouseEvent(with:.leftMouseDown,location:view.convert(point,to:nil),modifierFlags:[],
        timestamp:0,windowNumber:fixture.windowNumber,context:nil,eventNumber:1,clickCount:1,pressure:1)!
    receiver?.mouseDown(with:click)
    precondition(view.otherOpen && view.layoutFor(271,306)==306 && view.maxScroll>oldLimit)
    precondition(view.accessibilityLabel()?.contains("技能说明 120 tokens")==true)
    view.scroll=view.maxScroll+600
    precondition(abs(view.scroll-view.maxScroll)<1)
    view.toggle(2)
    precondition(view.layoutFor(271,306)==306 && view.selection==2 && view.otherOpen)
    precondition(view.row(2).minY-view.scroll>=89 && view.row(2).maxY-view.scroll<306)
    view.scroll=view.maxScroll
    let offset=view.row(3).minY-view.scroll
    view.toggle(3)
    precondition(view.layoutFor(271,306)==306 && view.selection==3 && view.scroll<=view.maxScroll)
    precondition(view.row(3).minY-view.scroll<=offset+1)
    detailed.git = .init(repo:"test",host:"GitHub",current:"main",branches:[
        .init(name:"main",current:true,remote:false),.init(name:"docs",current:false,remote:true)],total:2)
    view.snapshot=detailed
    precondition(view.layoutFor(271,306)==306 && !view.row(5).isEmpty)
    view.toggle(5)
    precondition(view.layoutFor(271,306)==306 && view.accessibilityLabel()?.contains("Git 分支")==true)
    view.reset()
    precondition(view.layoutFor(271,306)==90 && !view.otherOpen && !view.expanded &&
                 view.selection==nil && view.scroll==0 && nativeScroll.isHidden && view.rail.isHidden)
    let ranked=try! JSONDecoder().decode(Snapshot.self,from:Data(#"""
    {"serial":2,"used":12000,"composition":{"user":50,"assistant":40,"files":4000,"tools":7900,"other":10},
     "fileParts":[{"name":"README.md","tokens":200},{"name":"project/modules/components/DetailView.swift","tokens":3800}],
     "toolParts":[{"name":"read_file","tokens":100},{"name":"exec_command","tokens":7800}],
     "otherParts":{"memory":10},"goals":["目标"],"trend":[2000,12000]}
    """#.utf8))
    precondition(ranked.fileRows.map{$0.name}==["project/modules/components/DetailView.swift","README.md"])
    precondition(ranked.fileRows.map{$0.share}==["95.0%","5.0%"])
    precondition(ranked.toolRows.map{$0.tokens}==["7,800","100"])
    precondition(ranked.toolRows.first?.share=="98.7%")
    var broken=ranked
    broken.fileParts=[.init(name:"a",tokens:3999)]
    broken.toolParts=[.init(name:"b",tokens:7901),.init(name:"c",tokens:-1)]
    precondition(broken.fileRows.isEmpty && broken.toolRows.isEmpty)
    view.snapshot=ranked
    view.toggle(-1)
    precondition(view.layoutFor(271,306)==306)
    let files=SummaryView.filesToggle, tools=SummaryView.toolsToggle
    let previousTools=view.row(tools)
    let initialOther=view.otherRow
    func tapCategory(_ button:Int,_ x:CGFloat) {
        let location=CGPoint(x:x,y:view.row(button).midY-view.scroll)
        precondition(view.hitPoint(location)==button)
        view.toggle(button)
    }
    tapCategory(files,248)
    precondition(view.layoutFor(271,306)==306 && view.activeDetail==files)
    precondition(view.row(tools).minY>previousTools.minY && view.otherRow.minY>initialOther.minY)
    precondition(view.accessibilityLabel()?.contains("DetailView.swift 3,800 tokens，占该项 95.0%")==true)
    view.scroll=42
    for useEnglish in [true,false] {
        view.english=useEnglish
        precondition(view.layoutFor(271,306)==306 && view.expanded && view.activeDetail==files)
        precondition(view.scroll==42)
        let label=view.accessibilityLabel() ?? ""
        precondition(label.contains(useEnglish ? "Files read 4,000 tokens" : "读取文件 4,000 tokens"))
        precondition(label.contains("DetailView.swift 3,800 tokens"))
    }
    view.scroll=view.maxScroll
    tapCategory(tools,9)
    precondition(view.layoutFor(271,306)==306 && view.activeDetail==tools && !view.otherOpen)
    precondition(view.row(tools)==previousTools && view.otherRow.minY>initialOther.minY)
    precondition(view.accessibilityLabel()?.contains("exec_command 7,800 tokens")==true)
    precondition(view.accessibilityLabel()?.contains("DetailView.swift")==false)
    view.toggle(0)
    precondition(view.layoutFor(190,220)==220 && view.selection==0 && view.activeDetail==tools)
    view.toggle(SummaryView.otherToggle)
    precondition(view.layoutFor(190,220)==220 && view.otherOpen && view.selection==0)
    view.toggle(files)
    precondition(view.layoutFor(190,220)==220 && !view.otherOpen && view.selection==0)
    let offsetAfterOpen=view.scroll
    precondition(view.layoutFor(190,220)==220 && view.scroll==offsetAfterOpen)
    view.snapshot=broken
    precondition(view.layoutFor(190,220)==220 &&
        view.accessibilityLabel()?.contains("暂无可核对的明细")==true)
    broken.composition?["files"]=0
    broken.used=8000
    broken.fileParts=nil
    view.snapshot=broken
    precondition(view.layoutFor(190,220)==220 &&
        view.accessibilityLabel()?.contains("没有可识别的文件正文")==true)
    view.toggle(files)
    precondition(view.activeDetail==nil)
    view.toggle(tools)
    view.reset()
    precondition(view.layoutFor(271,306)==90 && view.activeDetail==nil && view.row(tools).isEmpty)
    print("Native summary tests passed")
}
