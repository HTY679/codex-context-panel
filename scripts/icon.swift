import AppKit

let dir = URL(fileURLWithPath: CommandLine.arguments[1])
try FileManager.default.createDirectory(at:dir, withIntermediateDirectories:true)
for size in [16, 32, 128, 256, 512] {
    for scale in [1, 2] {
        let px = size * scale
        let bitmap = NSBitmapImageRep(bitmapDataPlanes:nil, pixelsWide:px, pixelsHigh:px,
            bitsPerSample:8, samplesPerPixel:4, hasAlpha:true, isPlanar:false,
            colorSpaceName:.deviceRGB, bytesPerRow:0, bitsPerPixel:0)!
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep:bitmap)
        let ctx = NSGraphicsContext.current!.cgContext
        ctx.scaleBy(x:CGFloat(px)/1024, y:CGFloat(px)/1024)
        let tile = NSBezierPath(roundedRect:NSRect(x:96,y:96,width:832,height:832), xRadius:192, yRadius:192)
        NSGradient(starting:NSColor(srgbRed:0.12,green:0.20,blue:0.34,alpha:1),
                   ending:NSColor(srgbRed:0.04,green:0.07,blue:0.15,alpha:1))!.draw(in:tile,angle:-70)
        let outline = NSBezierPath(roundedRect:NSRect(x:226,y:268,width:572,height:488),xRadius:76,yRadius:76)
        NSColor.white.setStroke()
        outline.lineWidth = 44
        outline.stroke()
        ctx.setStrokeColor(NSColor.white.cgColor)
        ctx.setLineWidth(38)
        ctx.move(to:CGPoint(x:595,y:268)); ctx.addLine(to:CGPoint(x:595,y:756)); ctx.strokePath()
        for (y, width, color) in [(586,222,NSColor.white),(482,142,NSColor.white.withAlphaComponent(0.55)),
                (370,222,NSColor(srgbRed:0.24,green:0.87,blue:0.74,alpha:1))] {
            color.setFill()
            NSBezierPath(roundedRect:NSRect(x:300,y:y,width:width,height:46),xRadius:23,yRadius:23).fill()
        }
        NSBezierPath(roundedRect:NSRect(x:664,y:408,width:64,height:248),xRadius:32,yRadius:32).fill()
        NSGraphicsContext.restoreGraphicsState()
        let name = "icon_\(size)x\(size)" + (scale == 2 ? "@2x" : "") + ".png"
        try bitmap.representation(using:.png,properties:[:])!.write(to:dir.appendingPathComponent(name))
    }
}
