import AppKit
// Draws the app icon: one hub joined to four dots, in a rounded square.
let dir = CommandLine.arguments[1]
func draw(_ px: Int, _ name: String) {
    let r = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: px, pixelsHigh: px, bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    NSGraphicsContext.saveGraphicsState(); NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: r)
    let t = NSAffineTransform(); t.scale(by: CGFloat(px) / 1024); t.concat()
    NSBezierPath(roundedRect: NSRect(x: 100, y: 100, width: 824, height: 824), xRadius: 185, yRadius: 185).addClip()
    func c(_ r: CGFloat, _ g: CGFloat, _ b: CGFloat) -> NSColor { NSColor(srgbRed: r/255, green: g/255, blue: b/255, alpha: 1) }
    NSGradient(starting: c(24,28,58), ending: c(62,74,150))!.draw(in: NSRect(x: 100, y: 100, width: 824, height: 824), angle: 90)
    let m = NSPoint(x: 512, y: 512), dots: [(CGFloat, CGFloat, NSColor)] = [(290,724,c(255,159,64)), (734,724,c(48,190,190)), (290,300,c(255,99,146)), (734,300,c(140,132,255))]
    NSColor.white.withAlphaComponent(0.55).setStroke()
    for d in dots { let l = NSBezierPath(); l.lineWidth = 30; l.move(to: m); l.line(to: .init(x: d.0, y: d.1)); l.stroke() }
    func dot(_ x: CGFloat, _ y: CGFloat, _ s: CGFloat, _ col: NSColor) { col.setFill(); NSBezierPath(ovalIn: NSRect(x: x - s, y: y - s, width: 2 * s, height: 2 * s)).fill() }
    for d in dots { dot(d.0, d.1, 78, d.2) }; dot(512, 512, 128, .white)
    NSGraphicsContext.restoreGraphicsState()
    try! r.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: "\(dir)/\(name).png"))
}
for s in [16, 32, 128, 256, 512] { draw(s, "icon_\(s)x\(s)"); draw(s * 2, "icon_\(s)x\(s)@2x") }
