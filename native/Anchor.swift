import AppKit
import ApplicationServices

private func attr(_ el: AXUIElement, _ key:String) -> AnyObject? {
    var ptr: CFTypeRef?
    guard AXUIElementCopyAttributeValue(el, key as CFString, &ptr) == .success else {return nil}
    return ptr
}
private func element(_ el: AXUIElement, _ key:String) -> AXUIElement? {
    guard let obj = attr(el,key), CFGetTypeID(obj) == AXUIElementGetTypeID() else {return nil}
    return (obj as! AXUIElement)
}
private func bounds(_ el:AXUIElement) -> CGRect {
    var frame = CGRect.zero
    if let data = attr(el,"AXFrame"), CFGetTypeID(data) == AXValueGetTypeID() {
        AXValueGetValue(data as! AXValue, .cgRect, &frame)
    }
    return frame
}

// Read only labels in the top of the verified Summary. Chat text and the
// window title can be in a different language from the Codex interface.
enum SummaryLanguage {
    // Collapsible section headings are AXButtons in the desktop app.
    static func labelKeys(_ role:String?) -> [String] {
        switch role {
        case "AXButton","AXStaticText","AXHeading": return ["AXTitle","AXValue","AXDescription"]
        default: return []
        }
    }

    static func english(_ heading:String) -> Bool? {
        switch heading.trimmingCharacters(in:.whitespacesAndNewlines).lowercased() {
        case "summary","changes","subagents","sub-agents","sub agents","sources": return true
        case "摘要","概览","概覽","更改","變更","子智能体","子智能體","子智慧體","子代理","来源","來源": return false
        default: return nil
        }
    }
    static var systemEnglish:Bool {
        !(Locale.preferredLanguages.first ?? "en").lowercased().hasPrefix("zh")
    }
}

struct Anchor: Equatable {
    let native: CGRect
    let area: CGRect
    let window: CGRect
    var pet:CGRect = .zero
    var title:String = ""
    var headingEnglish:Bool?
    var english:Bool {headingEnglish ?? SummaryLanguage.systemEnglish}
    var preferredY:CGFloat {native.maxY+6}
    var nearPet:Bool {
        !pet.isEmpty && pet.insetBy(dx:-6,dy:-12).intersects(CGRect(x:native.minX,y:preferredY,width:native.width,height:92))
    }
    var wrapRight:Bool { nearPet && pet.minX-native.minX-margin >= 156 }
    var startY:CGFloat {nearPet && !wrapRight ? ceil(pet.maxY+18) : preferredY}
    var headerHeight:CGFloat {wrapRight ? max(112,ceil(pet.maxY+56-startY)) : 90}
    var margin: CGFloat { min(20, max(14, native.width * 0.07)).rounded() }
    var available: CGFloat { floor(min(area.maxY,window.maxY) - startY - 10) }
    init?(_ summary:CGRect,_ region:CGRect,_ window:CGRect) {
        guard summary.width >= 208, summary.height > 18, summary.width <= window.width * 0.72,
              summary.minX >= window.minX, summary.minY >= window.minY,
              abs(region.maxX - summary.maxX) <= 3, abs(region.minX - summary.minX) <= 3,
              abs(region.minY - summary.minY) <= 4, abs(window.maxX-region.maxX) <= 12,
              window.maxY - summary.maxY >= 50 else { return nil }
        native = summary
        area = region
        self.window = window
    }
    // AX is in screen points with the main display's top-left as the origin.
    func screenFrame(height:CGFloat, mainHeight:CGFloat) -> CGRect {
        CGRect(x:native.minX+margin-6, y:mainHeight-startY-height,
               width:native.width-2*margin+12, height:height)
    }
}

final class Locator {
    private var cached:(AXUIElement,AXUIElement,AXUIElement)?
    private var lastSearch=Date.distantPast
    private var mascot:AXUIElement?
    private var lastPetCheck=Date.distantPast
    private var heading:(node:AXUIElement, key:String)?
    private var lastHeadingCheck=Date.distantPast
    private var lastEnglish:Bool?

    private func language(_ group:AXUIElement, top:CGFloat) -> Bool? {
        if let h=heading, let text=attr(h.node,h.key) as? String,
           let value=SummaryLanguage.english(text) {
            lastEnglish=value
            return value
        }
        // On a locale change Electron can replace the heading altogether.
        // Allow immediate rediscovery, then back off while it is missing.
        if heading == nil && Date().timeIntervalSince(lastHeadingCheck)<1 {return lastEnglish}
        heading=nil
        lastHeadingCheck=Date()
        var budget=28
        func find(_ node:AXUIElement, depth:Int) -> Bool? {
            guard depth<10, budget>0 else {return nil}
            budget-=1
            let frame=bounds(node)
            if !frame.isEmpty && frame.minY>top+96 {return nil}
            let role=attr(node,"AXRole") as? String
            if role=="AXLink" || role=="AXTextField" || role=="AXTextArea" {return nil}
            for key in SummaryLanguage.labelKeys(role) {
                if let text=attr(node,key) as? String, let value=SummaryLanguage.english(text) {
                    heading=(node,key)
                    return value
                }
            }
            for child in ((attr(node,"AXChildren") as? [AXUIElement]) ?? []).prefix(8) {
                if let value=find(child,depth:depth+1) {return value}
            }
            return nil
        }
        if let value=find(group,depth:0) {lastEnglish=value}
        return lastEnglish
    }
    private func companion(_ app:AXUIElement, _ win:AXUIElement) -> CGRect {
        if let icon=mascot {
            let f=bounds(icon)
            if f.width>0 && f.width<=240 {return f}
            mascot=nil
        }
        if Date().timeIntervalSince(lastPetCheck)<2 {return .zero}
        lastPetCheck=Date()
        var budget=52
        func find(_ node:AXUIElement,_ depth:Int)->AXUIElement? {
            guard depth<22,budget>0 else {return nil}
            budget-=1
            if (attr(node,"AXDOMClassList") as? [String])?.contains("codex-avatar-button")==true {return node}
            for sub in ((attr(node,"AXChildren") as? [AXUIElement]) ?? []).prefix(8) {
                if let found=find(sub,depth+1) {return found}
            }
            return nil
        }
        for w in (attr(app,"AXWindows") as? [AXUIElement]) ?? [] where !CFEqual(w,win) {
            if let icon=find(w,0) {mascot=icon; return bounds(icon)}
        }
        return .zero
    }
    private var root:AXUIElement?
    private var lastPID:pid_t = 0
    func locate(pid:pid_t) -> Anchor? {
        if pid != lastPID {
            cached=nil; mascot=nil; lastEnglish=nil
            root = AXUIElementCreateApplication(pid)
            lastPID = pid
            if let app = root { AXUIElementSetMessagingTimeout(app,0.15) }
        }
        guard let app = root, let win = element(app,"AXFocusedWindow"),
              (attr(win,"AXSubrole") as? String) == "AXStandardWindow",
              attr(win,"AXMinimized") as? Bool != true else {return nil}
        let rect = bounds(win)
        guard rect.width > 440, rect.height > 200 else {return nil}

        func verified(_ pair:(AXUIElement,AXUIElement,AXUIElement)) -> Anchor? {
            let (window,region,group)=pair
            guard CFEqual(window,win),
                  (attr(group,"AXDOMClassList") as? [String])?.contains("group/summary-panel")==true,
                  attr(region,"AXSubrole") as? String=="AXLandmarkComplementary",
                  let owner=element(group,"AXWindow"), CFEqual(owner,win) else {return nil}
            guard var a=Anchor(bounds(group),bounds(region),rect) else {return nil}
            a.pet=companion(app,win)
            a.title=attr(win,"AXTitle") as? String ?? ""
            a.headingEnglish=language(group,top:a.native.minY)
            return a
        }
        if let pair=cached, let a=verified(pair) {return a}
        cached=nil
        heading=nil; lastHeadingCheck=Date.distantPast
        if Date().timeIntervalSince(lastSearch)<0.8 {return nil}
        lastSearch=Date()
        // Find the landmark by class and geometry. Skip chat bodies, sidebars and text nodes.
        var budget=130
        func search(_ node:AXUIElement, _ depth:Int,_ region:AXUIElement?) -> Anchor? {
            guard depth<28, budget>0 else {return nil}
            budget -= 1
            let b=bounds(node)
            if b.width>0 && (b.maxX < rect.maxX-12 || b.width<208 || b.minY>rect.minY+160) {return nil}
            let landmark=(attr(node,"AXSubrole") as? String=="AXLandmarkComplementary") ? node : region
            if let group=landmark,(attr(node,"AXDOMClassList") as? [String])?.contains("group/summary-panel")==true {
                let pair=(win,group,node)
                if let anchor=verified(pair) {cached=pair;return anchor}
            }
            if let children=attr(node,"AXChildren") as? [AXUIElement], children.count<90 {
                for child in children {
                    if let found=search(child,depth+1,landmark) {return found}
                }
            }
            return nil
        }
        return search(win,0,nil)
    }
}
