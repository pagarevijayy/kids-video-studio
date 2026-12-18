import Foundation
import AppKit
import CoreGraphics
import CoreText

// MARK: - Universal Render Manifest Models
struct WordTiming: Codable {
    let word: String
    let startSec: Double
    let endSec: Double
    let lineIndex: Int?
}

struct ActorSpec: Codable {
    let sprite: String
    let nx: Double      // normalized X (0..1)
    let ny: Double      // normalized Y (0..1, bottom-up)
    let size: Double    // relative to min(w, h), e.g. 0.35
    let anim: String?   // "bounce", "float", "sway"
    let phase: Double?
}

struct QuizChoice: Codable {
    let label: String
    let sprite: String
    let correct: Bool
    let badgeText: String?
}

struct RenderScene: Codable {
    let kind: String               // "intro", "flashcard", "counting_card", "rhyme_stanza", "quiz_reveal", "outro"
    let startSec: Double
    let durationSec: Double
    let skyTheme: String?          // "pastel", "night", "sunny", "sunset"
    let bgTop: String?
    let bgBottom: String?
    let accent: String?

    // Intro / Outro
    let titleLines: [String]?
    let subtitle: String?
    let ctaText: String?
    let paradeSprites: [String]?
    let cornerLeftSprite: String?
    let cornerRightSprite: String?

    // Flashcard / Counting Card / Grid Card
    let badgePrimary: String?
    let badgeSecondary: String?
    let word: String?
    let tagline: String?
    let repeatPrompt: String?
    let sprite: String?
    let presenterSprite: String?
    let sprites: [String]?
    let hideItemNumbers: Bool?
    let ribbonItems: [String]?
    let ribbonActiveIndex: Int?
    let popTimeSec: Double?
    let spriteTimeSec: Double?
    let wordTimeSec: Double?
    let countTarget: Int?
    let countTimesSec: [Double]?
    let celebrateTimeSec: Double?

    // Rhyme Stanza (Poems & Songs)
    let stanzaLines: [String]?
    let wordTimings: [WordTiming]?
    let actors: [ActorSpec]?

    // Quiz Reveal
    let question: String?
    let questionSprites: [String]?
    let choices: [QuizChoice]?
    let revealTimeSec: Double?
}

struct RenderManifest: Codable {
    let fps: Int
    let width: Int
    let height: Int
    let headerLabel: String?
    let fontName: String?
    let totalDurationSec: Double
    let scenes: [RenderScene]
}

var gFontName: String = "ArialRoundedMTBold"

// MARK: - Color & Easing Utilities
func rgb(_ hex: String) -> (CGFloat, CGFloat, CGFloat) {
    let s = hex.trimmingCharacters(in: CharacterSet(charactersIn: "#"))
    guard s.count == 6, let val = UInt32(s, radix: 16) else { return (1, 1, 1) }
    return (
        CGFloat((val >> 16) & 0xFF) / 255.0,
        CGFloat((val >> 8) & 0xFF) / 255.0,
        CGFloat(val & 0xFF) / 255.0
    )
}

func cgColor(_ hex: String, alpha: CGFloat = 1.0) -> CGColor {
    let (r, g, b) = rgb(hex)
    return CGColor(red: r, green: g, blue: b, alpha: alpha)
}

func cgRGB(_ r: CGFloat, _ g: CGFloat, _ b: CGFloat, _ a: CGFloat = 1.0) -> CGColor {
    CGColor(red: r, green: g, blue: b, alpha: a)
}

func clamp01(_ x: Double) -> Double { max(0.0, min(1.0, x)) }

func easeOutBack(_ t: Double, overshoot: Double = 1.70158) -> Double {
    let x = clamp01(t) - 1.0
    return 1.0 + (overshoot + 1.0) * x * x * x + overshoot * x * x
}

func easeOutCubic(_ t: Double) -> Double {
    let x = 1.0 - clamp01(t)
    return 1.0 - x * x * x
}

func springBounce(_ t: Double) -> Double {
    let x = clamp01(t)
    if x < 0.001 { return 0.0 }
    if x > 0.999 { return 1.0 }
    return 1.0 - exp(-6.5 * x) * cos(11.0 * x)
}

// MARK: - Shared Vector Primitives
func drawRoundedRectPath(_ ctx: CGContext, rect: CGRect, radius: CGFloat) {
    ctx.addPath(CGPath(roundedRect: rect, cornerWidth: radius, cornerHeight: radius, transform: nil))
}

func loadRoundedFont(size: CGFloat) -> CTFont {
    if let desc = CTFontDescriptorCreateWithNameAndSize(gFontName as CFString, size) as CTFontDescriptor? {
        return CTFontCreateWithFontDescriptor(desc, size, nil)
    }
    return CTFontCreateWithName("Helvetica-Bold" as CFString, size, nil)
}

func drawStyledText(
    _ ctx: CGContext,
    text: String,
    center: CGPoint,
    fontSize: CGFloat,
    fillColor: CGColor,
    strokeColor: CGColor? = nil,
    strokeWidth: CGFloat = 0,
    shadowOffset: CGSize = CGSize(width: 0, height: -6),
    shadowAlpha: CGFloat = 0.22
) {
    let font = loadRoundedFont(size: fontSize)
    let line = CTLineCreateWithAttributedString(NSAttributedString(string: text, attributes: [.font: font, .foregroundColor: fillColor]))
    let bounds = CTLineGetBoundsWithOptions(line, [.useGlyphPathBounds])
    let drawX = center.x - bounds.midX
    let drawY = center.y - bounds.midY

    ctx.saveGState()
    if shadowAlpha > 0 {
        ctx.setShadow(offset: shadowOffset, blur: 8, color: cgRGB(0, 0, 0, shadowAlpha))
    }
    if let sColor = strokeColor, strokeWidth > 0 {
        ctx.setLineJoin(.round)
        ctx.setLineCap(.round)
        ctx.setMiterLimit(2.0)
        let strokeLine = CTLineCreateWithAttributedString(NSAttributedString(string: text, attributes: [.font: font, .strokeColor: sColor, .strokeWidth: strokeWidth * 2.0]))
        ctx.textPosition = CGPoint(x: drawX, y: drawY)
        CTLineDraw(strokeLine, ctx)
        ctx.setShadow(offset: .zero, blur: 0, color: nil)
    }
    ctx.textPosition = CGPoint(x: drawX, y: drawY)
    CTLineDraw(line, ctx)
    ctx.restoreGState()
}

func drawSparkleStar(_ ctx: CGContext, x: CGFloat, y: CGFloat, radius: CGFloat, rotation: CGFloat, color: CGColor) {
    ctx.saveGState()
    ctx.translateBy(x: x, y: y)
    ctx.rotate(by: rotation)
    ctx.setFillColor(color)
    ctx.beginPath()
    for i in 0..<8 {
        let r = (i % 2 == 0) ? radius : radius * 0.34
        let a = CGFloat(i) * (.pi / 4.0)
        let pt = CGPoint(x: cos(a) * r, y: sin(a) * r)
        if i == 0 { ctx.move(to: pt) } else { ctx.addLine(to: pt) }
    }
    ctx.closePath()
    ctx.fillPath()
    ctx.restoreGState()
}

func drawSunbeams(_ ctx: CGContext, cx: CGFloat, cy: CGFloat, radius: CGFloat, angle: CGFloat, rays: Int = 14, color: CGColor) {
    ctx.saveGState()
    ctx.translateBy(x: cx, y: cy)
    ctx.rotate(by: angle)
    ctx.setFillColor(color)
    let step = (2.0 * CGFloat.pi) / CGFloat(rays)
    let halfW = step * 0.24
    for i in 0..<rays {
        let a = CGFloat(i) * step
        ctx.beginPath()
        ctx.move(to: .zero)
        ctx.addLine(to: CGPoint(x: cos(a - halfW) * radius, y: sin(a - halfW) * radius))
        ctx.addLine(to: CGPoint(x: cos(a + halfW) * radius, y: sin(a + halfW) * radius))
        ctx.closePath()
        ctx.fillPath()
    }
    ctx.restoreGState()
}

func drawCloud(_ ctx: CGContext, x: CGFloat, y: CGFloat, scale: CGFloat, alpha: CGFloat = 0.85) {
    ctx.saveGState()
    ctx.translateBy(x: x, y: y)
    ctx.scaleBy(x: scale, y: scale)
    ctx.setFillColor(cgRGB(1, 1, 1, alpha))
    for (px, py, r) in [(-65.0, -8.0, 36.0), (-25.0, 16.0, 46.0), (28.0, 12.0, 42.0), (68.0, -6.0, 32.0), (0.0, -14.0, 40.0)] {
        ctx.fillEllipse(in: CGRect(x: px - r, y: py - r, width: r * 2, height: r * 2))
    }
    ctx.fill(CGRect(x: -68, y: -44, width: 138, height: 34))
    ctx.restoreGState()
}

func drawBackdrop(_ ctx: CGContext, w: CGFloat, h: CGFloat, scene: RenderScene, tGlobal: Double) {
    let theme = scene.skyTheme ?? "pastel"
    let defaultTop: String
    let defaultBot: String
    switch theme {
    case "night":
        defaultTop = "#0F172A"; defaultBot = "#312E81"
    case "dark", "tech":
        defaultTop = "#0B1120"; defaultBot = "#1E293B"
    case "clean", "studio":
        defaultTop = "#F8FAFC"; defaultBot = "#E2E8F0"
    case "sunset":
        defaultTop = "#FF9A8B"; defaultBot = "#FFECD2"
    case "sunny":
        defaultTop = "#B5EAFF"; defaultBot = "#FFF4C7"
    default:
        defaultTop = "#E0F7FA"; defaultBot = "#FFFDE7"
    }

    let topHex = scene.bgTop ?? defaultTop
    let botHex = scene.bgBottom ?? defaultBot
    let cs = CGColorSpaceCreateDeviceRGB()
    if let grad = CGGradient(colorsSpace: cs, colors: [cgColor(topHex), cgColor(botHex)] as CFArray, locations: [0.0, 1.0]) {
        ctx.drawLinearGradient(grad, start: CGPoint(x: 0, y: h), end: CGPoint(x: 0, y: 0), options: [])
    }

    let accent = scene.accent ?? "#2EC4B6"
    if theme == "dark" || theme == "tech" {
        // Minimalist geometric dot grid + subtle animated accent glow
        let (ar, ag, ab) = rgb(accent)
        let step: CGFloat = 64
        ctx.setFillColor(cgRGB(1, 1, 1, 0.08))
        var y: CGFloat = step * 0.5
        while y < h {
            var x: CGFloat = step * 0.5
            while x < w {
                ctx.fillEllipse(in: CGRect(x: x - 2, y: y - 2, width: 4, height: 4))
                x += step
            }
            y += step
        }
        let gx = w * 0.5 + CGFloat(sin(tGlobal * 0.6) * 80.0)
        let gy = h * 0.55 + CGFloat(cos(tGlobal * 0.5) * 50.0)
        if let rad = CGGradient(colorsSpace: cs, colors: [cgRGB(ar, ag, ab, 0.22), cgRGB(ar, ag, ab, 0.0)] as CFArray, locations: [0.0, 1.0]) {
            ctx.drawRadialGradient(rad, startCenter: CGPoint(x: gx, y: gy), startRadius: 10, endCenter: CGPoint(x: gx, y: gy), endRadius: max(w, h) * 0.55, options: [])
        }
        return
    } else if theme == "clean" || theme == "studio" {
        // Clean modern studio backdrop with soft accent glow
        let (ar, ag, ab) = rgb(accent)
        if let rad = CGGradient(colorsSpace: cs, colors: [cgRGB(ar, ag, ab, 0.14), cgRGB(ar, ag, ab, 0.0)] as CFArray, locations: [0.0, 1.0]) {
            ctx.drawRadialGradient(rad, startCenter: CGPoint(x: w * 0.5, y: h * 0.52), startRadius: 20, endCenter: CGPoint(x: w * 0.5, y: h * 0.52), endRadius: max(w, h) * 0.60, options: [])
        }
        return
    }

    if theme == "night" {
        // Twinkling starry night sky + glowing moon
        for i in 0..<42 {
            let s = Double(i) * 97.3
            let sx = CGFloat((s * 31.0).truncatingRemainder(dividingBy: Double(w)))
            let sy = h * 0.25 + CGFloat((s * 17.0).truncatingRemainder(dividingBy: Double(h * 0.70)))
            let twinkle = CGFloat(0.45 + 0.55 * sin(tGlobal * 3.5 + s))
            drawSparkleStar(ctx, x: sx, y: sy, radius: CGFloat(6 + (i % 3) * 4) * twinkle, rotation: CGFloat(s), color: cgRGB(1, 0.96, 0.65, 0.85 * twinkle))
        }
        // Glowing crescent moon
        let mx = w * 0.84, my = h * 0.83
        ctx.saveGState()
        ctx.setShadow(offset: .zero, blur: 40, color: cgRGB(1, 0.95, 0.6, 0.55))
        ctx.setFillColor(cgColor("#FFF3B0"))
        ctx.fillEllipse(in: CGRect(x: mx - 62, y: my - 62, width: 124, height: 124))
        ctx.restoreGState()
        ctx.setFillColor(cgColor(topHex))
        ctx.fillEllipse(in: CGRect(x: mx - 30, y: my - 46, width: 108, height: 108))
    } else {
        drawSunbeams(ctx, cx: w * 0.55, cy: h * 0.54, radius: max(w, h) * 0.85, angle: CGFloat(tGlobal * 0.20), rays: 14, color: cgRGB(1, 1, 1, 0.26))
        let c1 = ((tGlobal * 34 + 120).truncatingRemainder(dividingBy: Double(w + 340))) - 170
        let c2 = ((tGlobal * 22 + 800).truncatingRemainder(dividingBy: Double(w + 340))) - 170
        drawCloud(ctx, x: CGFloat(c1), y: h - (h > w ? 270 : 185), scale: h > w ? 1.05 : 1.25)
        drawCloud(ctx, x: CGFloat(c2), y: h - (h > w ? 380 : 250), scale: h > w ? 0.85 : 0.95)
    }

    // Hills (dark emerald for night, bright meadow for day)
    let hillH: CGFloat = h > w ? 245 : 140
    ctx.saveGState()
    if theme == "night" {
        ctx.setFillColor(cgColor("#1E3A5F", alpha: 0.7))
    } else {
        let (ar, ag, ab) = rgb(accent)
        ctx.setFillColor(cgRGB(0.62 * 0.7 + ar * 0.3, 0.88 * 0.8 + ag * 0.2, 0.54 * 0.7 + ab * 0.3, 0.55))
    }
    ctx.beginPath()
    ctx.move(to: CGPoint(x: 0, y: 0))
    ctx.addLine(to: CGPoint(x: 0, y: hillH + 45))
    ctx.addQuadCurve(to: CGPoint(x: w * 0.55, y: hillH + 65), control: CGPoint(x: w * 0.28, y: hillH + 115))
    ctx.addQuadCurve(to: CGPoint(x: w, y: hillH + 35), control: CGPoint(x: w * 0.82, y: hillH + 15))
    ctx.addLine(to: CGPoint(x: w, y: 0))
    ctx.closePath()
    ctx.fillPath()

    let gColors = theme == "night"
        ? [cgColor("#1B4332"), cgColor("#081C15")]
        : [cgRGB(0.55, 0.88, 0.44, 1.0), cgRGB(0.38, 0.76, 0.32, 1.0)]
    if let grad = CGGradient(colorsSpace: cs, colors: gColors as CFArray, locations: [0.0, 1.0]) {
        ctx.beginPath()
        ctx.move(to: CGPoint(x: 0, y: 0))
        ctx.addLine(to: CGPoint(x: 0, y: hillH))
        ctx.addQuadCurve(to: CGPoint(x: w * 0.52, y: hillH + 15), control: CGPoint(x: w * 0.25, y: hillH - 35))
        ctx.addQuadCurve(to: CGPoint(x: w, y: hillH + 10), control: CGPoint(x: w * 0.80, y: hillH + 58))
        ctx.addLine(to: CGPoint(x: w, y: 0))
        ctx.closePath()
        ctx.clip()
        ctx.drawLinearGradient(grad, start: CGPoint(x: 0, y: hillH + 60), end: CGPoint(x: 0, y: 0), options: [])
    }
    ctx.restoreGState()
}

// MARK: - Sprite Cache & Drawing
var spriteCache = [String: CGImage]()

func getSprite(_ path: String?) -> CGImage? {
    guard let p = path, !p.isEmpty else { return nil }
    if let cached = spriteCache[p] { return cached }
    guard let img = NSImage(contentsOfFile: p),
          let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
        return nil
    }
    spriteCache[p] = cg
    return cg
}

func drawSpriteCentered(_ ctx: CGContext, sprite: CGImage, center: CGPoint, maxDim: CGFloat, scaleX: CGFloat, scaleY: CGFloat, rotation: CGFloat) {
    let sw = CGFloat(sprite.width), sh = CGFloat(sprite.height)
    let fit = maxDim / max(sw, sh)
    let dw = sw * fit, dh = sh * fit
    ctx.saveGState()
    ctx.translateBy(x: center.x, y: center.y)
    ctx.rotate(by: rotation)
    ctx.scaleBy(x: scaleX, y: scaleY)
    ctx.setShadow(offset: CGSize(width: 0, height: -12), blur: 22, color: cgRGB(0, 0, 0, 0.18))
    ctx.draw(sprite, in: CGRect(x: -dw / 2, y: -dh / 2, width: dw, height: dh))
    ctx.restoreGState()
}

// MARK: - Progress Ribbon
func drawRibbon(_ ctx: CGContext, w: CGFloat, h: CGFloat, items: [String], activeIdx: Int, headerLabel: String?, time: Double) {
    let isVert = h > w
    if isVert, let hdr = headerLabel, !hdr.isEmpty {
        let hdrW: CGFloat = 440, hdrH: CGFloat = 50
        ctx.saveGState()
        ctx.setFillColor(cgRGB(1, 1, 1, 0.88))
        drawRoundedRectPath(ctx, rect: CGRect(x: w / 2 - hdrW / 2, y: h - 100, width: hdrW, height: hdrH), radius: 25)
        ctx.fillPath()
        drawStyledText(ctx, text: hdr, center: CGPoint(x: w / 2, y: h - 75), fontSize: 24, fillColor: cgColor("#1D3557"), shadowAlpha: 0)
        ctx.restoreGState()
    }

    guard !items.isEmpty else { return }
    let count = items.count
    let pillW: CGFloat = isVert ? min(86.0, (w - 140.0) / CGFloat(count)) : min(58.0, (w - 220.0) / CGFloat(count))
    let gap: CGFloat = isVert ? 12.0 : 8.0
    let totalW = CGFloat(count) * pillW + CGFloat(count - 1) * gap
    let startX = (w - totalW) / 2.0
    let yCenter: CGFloat = isVert ? (h - 175) : (h - 54)

    ctx.saveGState()
    ctx.setFillColor(cgRGB(1, 1, 1, 0.55))
    drawRoundedRectPath(ctx, rect: CGRect(x: startX - 20, y: yCenter - (isVert ? 42 : 32), width: totalW + 40, height: isVert ? 84 : 64), radius: 28)
    ctx.fillPath()
    ctx.restoreGState()

    let rainbow = ["#E63946", "#F77F00", "#F4A261", "#2A9D8F", "#118AB2", "#7209B7", "#D81B60"]
    for (i, ch) in items.enumerated() {
        let isActive = (i == activeIdx)
        let isDone = (activeIdx >= 0 && i < activeIdx)
        let cx = startX + CGFloat(i) * (pillW + gap) + pillW / 2.0
        let bob = isActive ? CGFloat(sin(time * 7.0) * 5.0) : 0
        let sz: CGFloat = isActive ? (isVert ? 74 : 56) : (isVert ? 60 : 44)
        let colHex = rainbow[i % rainbow.count]

        ctx.saveGState()
        if isActive {
            ctx.setShadow(offset: CGSize(width: 0, height: -4), blur: 10, color: cgColor(colHex, alpha: 0.6))
            ctx.setFillColor(cgColor(colHex))
        } else if isDone {
            ctx.setFillColor(cgColor(colHex, alpha: 0.80))
        } else {
            ctx.setFillColor(cgRGB(1, 1, 1, 0.88))
        }
        drawRoundedRectPath(ctx, rect: CGRect(x: cx - sz / 2, y: yCenter - sz / 2 + bob, width: sz, height: sz), radius: isActive ? 20 : 14)
        ctx.fillPath()
        ctx.restoreGState()

        drawStyledText(ctx, text: ch, center: CGPoint(x: cx, y: yCenter + bob), fontSize: isActive ? (isVert ? 40 : 32) : (isVert ? 32 : 24), fillColor: (isActive || isDone) ? cgRGB(1, 1, 1, 1) : cgColor("#4A5568"), shadowAlpha: 0)
    }
}

// MARK: - Scene Renderers
func renderIntro(_ ctx: CGContext, w: CGFloat, h: CGFloat, scene: RenderScene, tScene: Double, tGlobal: Double) {
    let isVert = h > w
    if let lSp = getSprite(scene.cornerLeftSprite) {
        let e = CGFloat(springBounce((tScene - 0.15) / 0.75))
        if e > 0.01 {
            drawSpriteCentered(ctx, sprite: lSp, center: CGPoint(x: isVert ? 230 : 260, y: isVert ? 1620 : h * 0.68 + CGFloat(sin(tGlobal * 2.4) * 12)), maxDim: isVert ? 250 : 250, scaleX: e, scaleY: e, rotation: CGFloat(sin(tGlobal * 1.8) * 0.05))
        }
    }
    if let rSp = getSprite(scene.cornerRightSprite) {
        let e = CGFloat(springBounce((tScene - 0.25) / 0.75))
        if e > 0.01 {
            drawSpriteCentered(ctx, sprite: rSp, center: CGPoint(x: isVert ? w - 220 : w - 260, y: isVert ? 1620 : h * 0.68 + CGFloat(cos(tGlobal * 2.8) * 14)), maxDim: isVert ? 230 : 230, scaleX: e, scaleY: e, rotation: CGFloat(sin(tGlobal * 2.2) * 0.08))
        }
    }

    let lines = scene.titleLines ?? ["WELCOME!"]
    let titleScale = CGFloat(easeOutBack((tScene - 0.08) / 0.65))
    if titleScale > 0.01 {
        ctx.saveGState()
        ctx.translateBy(x: w / 2, y: isVert ? 1290 : h * 0.68)
        ctx.scaleBy(x: titleScale, y: titleScale)
        let palette = ["#FF3366", "#FF9F1C", "#2EC4B6"]
        let stepY: CGFloat = isVert ? 128 : 138
        let startY = CGFloat(lines.count - 1) * stepY * 0.5
        for (idx, line) in lines.enumerated() {
            let fs: CGFloat = idx == 0 ? (isVert ? 132 : 144) : (isVert ? 98 : 108)
            drawStyledText(ctx, text: line, center: CGPoint(x: 0, y: startY - CGFloat(idx) * stepY), fontSize: fs, fillColor: cgColor(palette[idx % palette.count]), strokeColor: cgRGB(1, 1, 1, 1), strokeWidth: 14, shadowOffset: CGSize(width: 0, height: -9), shadowAlpha: 0.24)
        }
        ctx.restoreGState()
    }

    if let sub = scene.subtitle, !sub.isEmpty {
        let a = CGFloat(easeOutCubic((tScene - 0.55) / 0.5))
        if a > 0.01 {
            ctx.saveGState()
            ctx.setAlpha(a)
            let pw: CGFloat = isVert ? 620 : 680, ph: CGFloat = 76
            let py: CGFloat = isVert ? 975 : h * 0.44
            let rect = CGRect(x: w / 2 - pw / 2, y: py - ph / 2, width: pw, height: ph)
            ctx.setFillColor(cgColor(scene.accent ?? "#2EC4B6"))
            drawRoundedRectPath(ctx, rect: rect, radius: 38)
            ctx.fillPath()
            ctx.setStrokeColor(cgRGB(1, 1, 1, 1))
            ctx.setLineWidth(5)
            drawRoundedRectPath(ctx, rect: rect, radius: 38)
            ctx.strokePath()
            drawStyledText(ctx, text: sub, center: CGPoint(x: w / 2, y: py), fontSize: isVert ? 36 : 38, fillColor: cgRGB(1, 1, 1, 1), shadowAlpha: 0.14)
            ctx.restoreGState()
        }
    }

    let parade = (scene.paradeSprites ?? []).compactMap { getSprite($0) }
    if !parade.isEmpty {
        let maxShow = isVert ? min(4, parade.count) : min(6, parade.count)
        let spX: CGFloat = isVert ? 235 : min(265.0, (w - 320.0) / CGFloat(maxShow))
        let sx0 = w / 2 - spX * CGFloat(maxShow - 1) / 2.0
        for idx in 0..<maxShow {
            let e = springBounce((tScene - 0.25 - Double(idx) * 0.1) / 0.8)
            let bob = abs(sin(tGlobal * 4.6 + Double(idx) * 0.9)) * 28.0
            let tilt = sin(tGlobal * 3.8 + Double(idx) * 1.1) * 0.08
            if e > 0.01 {
                drawSpriteCentered(ctx, sprite: parade[idx], center: CGPoint(x: sx0 + CGFloat(idx) * spX, y: (isVert ? 520 : 265) + CGFloat(bob)), maxDim: isVert ? 220 : 240, scaleX: CGFloat(e), scaleY: CGFloat(e), rotation: CGFloat(tilt))
            }
        }
    }
}

func renderFlashcard(_ ctx: CGContext, w: CGFloat, h: CGFloat, scene: RenderScene, headerLabel: String?, tScene: Double, tGlobal: Double) {
    let isVert = h > w
    let accent = scene.accent ?? "#E63946"
    drawRibbon(ctx, w: w, h: h, items: scene.ribbonItems ?? [], activeIdx: scene.ribbonActiveIndex ?? -1, headerLabel: headerLabel, time: tGlobal)

    // 1. Badge Card & Optional Kid Presenter
    let presenter = getSprite(scene.presenterSprite)
    let hasPresenter = (presenter != nil)
    let tPop = (tScene - (scene.popTimeSec ?? 0.12)) / 0.58
    let badgeScale = CGFloat(easeOutBack(tPop, overshoot: 2.0))
    let badgeCenter: CGPoint = hasPresenter
        ? CGPoint(x: isVert ? 275 : 890, y: isVert ? 1455 : 685)
        : CGPoint(x: isVert ? w / 2 : 420, y: isVert ? 1445 : 580)
    if badgeScale > 0.01 {
        let pulse = 1.0 + CGFloat(sin(tGlobal * 3.5) * 0.025)
        let s = badgeScale * pulse
        ctx.saveGState()
        ctx.translateBy(x: badgeCenter.x, y: badgeCenter.y)
        ctx.scaleBy(x: s, y: s)

        let cw: CGFloat = hasPresenter ? (isVert ? 270 : 290) : (isVert ? 400 : 470)
        let ch: CGFloat = hasPresenter ? (isVert ? 220 : 240) : (isVert ? 350 : 470)
        let cardRect = CGRect(x: -cw / 2, y: -ch / 2, width: cw, height: ch)
        ctx.saveGState()
        ctx.setShadow(offset: CGSize(width: 0, height: -12), blur: 26, color: cgRGB(0, 0, 0, 0.19))
        ctx.setFillColor(cgRGB(1, 1, 1, 0.95))
        drawRoundedRectPath(ctx, rect: cardRect, radius: hasPresenter ? 56 : (isVert ? 74 : 90))
        ctx.fillPath()
        ctx.restoreGState()

        ctx.setStrokeColor(cgColor(accent))
        ctx.setLineWidth(hasPresenter ? 11 : (isVert ? 14 : 16))
        drawRoundedRectPath(ctx, rect: cardRect.insetBy(dx: 11, dy: 11), radius: hasPresenter ? 46 : (isVert ? 64 : 78))
        ctx.strokePath()

        let prim = scene.badgePrimary ?? ""
        if let sec = scene.badgeSecondary, !sec.isEmpty {
            if sec.count > 2 || hasPresenter {
                drawStyledText(ctx, text: prim, center: CGPoint(x: 0, y: hasPresenter ? 26 : 30), fontSize: hasPresenter ? 110 : (isVert ? 160 : 190), fillColor: cgColor(accent), strokeColor: cgRGB(1, 1, 1, 1), strokeWidth: 6, shadowOffset: CGSize(width: 0, height: -5), shadowAlpha: 0.18)
                drawStyledText(ctx, text: sec.uppercased(), center: CGPoint(x: 0, y: hasPresenter ? -62 : -85), fontSize: hasPresenter ? 34 : 42, fillColor: cgColor("#1D3557"), shadowAlpha: 0.12)
            } else {
                drawStyledText(ctx, text: prim, center: CGPoint(x: isVert ? -52 : -58, y: 10), fontSize: isVert ? 220 : 270, fillColor: cgColor(accent), strokeColor: cgRGB(1, 1, 1, 1), strokeWidth: 8, shadowOffset: CGSize(width: 0, height: -7), shadowAlpha: 0.19)
                drawStyledText(ctx, text: sec, center: CGPoint(x: isVert ? 98 : 118, y: -28), fontSize: isVert ? 150 : 185, fillColor: cgColor("#2B2D42"), strokeColor: cgRGB(1, 1, 1, 1), strokeWidth: 6, shadowOffset: CGSize(width: 0, height: -5), shadowAlpha: 0.16)
            }
        } else {
            drawStyledText(ctx, text: prim, center: .zero, fontSize: hasPresenter ? 128 : (isVert ? 210 : 250), fillColor: cgColor(accent), strokeColor: cgRGB(1, 1, 1, 1), strokeWidth: 8, shadowOffset: CGSize(width: 0, height: -7), shadowAlpha: 0.19)
        }
        ctx.restoreGState()
    }

    // 1b. Kid Presenter Sprite (showing the body part on stage!)
    if let pSp = presenter {
        let pScale = CGFloat(springBounce((tScene - 0.18) / 0.70))
        if pScale > 0.01 {
            let px: CGFloat = isVert ? 295 : 370
            let pBaseY: CGFloat = isVert ? 915 : 535
            let pGroundY: CGFloat = isVert ? 675 : 270
            let pBob = abs(sin(tGlobal * 3.6)) * 14.0
            let pTilt = sin(tGlobal * 2.8) * 0.04
            ctx.saveGState()
            ctx.setFillColor(cgRGB(0, 0, 0, 0.16))
            ctx.fillEllipse(in: CGRect(x: px - 140, y: pGroundY - 20, width: 280, height: 40))
            ctx.restoreGState()
            drawSpriteCentered(ctx, sprite: pSp, center: CGPoint(x: px, y: pBaseY + CGFloat(pBob)), maxDim: isVert ? 450 : 520, scaleX: pScale, scaleY: pScale, rotation: CGFloat(pTilt))
        }
    }

    // 2. Hero Character Sprite
    let tSprite = tScene - (scene.spriteTimeSec ?? 0.88)
    if tSprite >= 0 {
        let bp = clamp01(tSprite / 0.70)
        let dropY = (1.0 - easeOutCubic(min(1.0, bp * 1.4))) * (isVert ? 360.0 : 450.0)
        let extraBounce = abs(sin(bp * .pi * 2.2)) * (1.0 - bp) * 80.0
        let idleBob = tSprite > 0.70 ? abs(sin((tSprite - 0.70) * 4.4)) * 26.0 : 0.0
        let idleTilt = tSprite > 0.70 ? sin((tSprite - 0.70) * 3.4) * 0.075 : 0.0

        var sx: CGFloat = 1.0, sy: CGFloat = 1.0
        if bp < 1.0 {
            let sc = sin(bp * .pi * 3.0) * (1.0 - bp) * 0.16
            sy = CGFloat(1.0 + sc); sx = CGFloat(1.0 - sc * 0.75)
        } else {
            let br = sin((tSprite - 0.70) * 4.4) * 0.03
            sy = CGFloat(1.0 + br); sx = CGFloat(1.0 - br * 0.5)
        }

        let mx: CGFloat = hasPresenter ? (isVert ? 785 : 1460) : (isVert ? w / 2 : 1320)
        let baseY: CGFloat = hasPresenter ? (isVert ? 915 : 575) : (isVert ? 845 : 570)
        let groundY: CGFloat = hasPresenter ? (isVert ? 685 : 295) : (isVert ? 560 : 290)
        let my = baseY + CGFloat(dropY + extraBounce + idleBob)

        let shadowScale = max(0.4, 1.0 - max(0.0, Double(my - baseY)) / 550.0)
        ctx.saveGState()
        ctx.setFillColor(cgRGB(0, 0, 0, 0.18 * CGFloat(shadowScale)))
        let sw = (hasPresenter && isVert ? 240.0 : 335.0) * CGFloat(shadowScale), sh = 45 * CGFloat(shadowScale)
        ctx.fillEllipse(in: CGRect(x: mx - sw / 2, y: groundY - sh / 2, width: sw, height: sh))
        ctx.restoreGState()

        let orbitDist = (hasPresenter && isVert) ? 210.0 : 285.0
        for sIdx in 0..<8 {
            let angle = Double(sIdx) * (.pi / 4.0) + tGlobal * 0.72
            let dist = orbitDist + sin(tGlobal * 3.0 + Double(sIdx)) * 22.0
            let spX = mx + CGFloat(cos(angle) * dist)
            let spY = baseY + CGFloat(sin(angle) * dist * 0.80)
            let tw = CGFloat(0.55 + 0.45 * sin(tGlobal * 6.0 + Double(sIdx) * 1.4))
            drawSparkleStar(ctx, x: spX, y: spY, radius: 18 * tw, rotation: CGFloat(tGlobal * 1.6 + Double(sIdx)), color: cgRGB(1, 0.92, 0.35, 0.92 * tw))
        }

        if let sp = getSprite(scene.sprite) {
            let popS = CGFloat(min(1.0, easeOutCubic(tSprite / 0.25)))
            drawSpriteCentered(ctx, sprite: sp, center: CGPoint(x: mx, y: my), maxDim: hasPresenter ? (isVert ? 420 : 475) : (isVert ? 500 : 490), scaleX: sx * popS, scaleY: sy * popS, rotation: CGFloat(idleTilt))
        }
    }

    // 3. Word Banner, Tagline, Repeat Prompt
    let tWord = tScene - (scene.wordTimeSec ?? 1.20)
    if tWord >= 0 {
        if let wText = scene.word, !wText.isEmpty {
            let ws = CGFloat(easeOutBack(tWord / 0.52))
            if ws > 0.01 {
                ctx.saveGState()
                ctx.translateBy(x: w / 2, y: hasPresenter ? (isVert ? 515 : 142) : (isVert ? 440 : 138))
                ctx.scaleBy(x: ws, y: ws)
                let font = loadRoundedFont(size: isVert ? 76 : 92)
                let full = wText.uppercased()
                let mStr = NSMutableAttributedString()
                mStr.append(NSAttributedString(string: String(full.prefix(1)), attributes: [.font: font, .foregroundColor: cgColor(accent)]))
                mStr.append(NSAttributedString(string: String(full.dropFirst()), attributes: [.font: font, .foregroundColor: cgColor("#1D3557")]))
                let line = CTLineCreateWithAttributedString(mStr)
                let bounds = CTLineGetBoundsWithOptions(line, [.useGlyphPathBounds])
                let pillW = min(w - 80, max(440, bounds.width + 105))
                let pillH: CGFloat = isVert ? 122 : 134
                let pillRect = CGRect(x: -pillW / 2, y: -pillH / 2, width: pillW, height: pillH)
                ctx.saveGState()
                ctx.setShadow(offset: CGSize(width: 0, height: -10), blur: 18, color: cgRGB(0, 0, 0, 0.18))
                ctx.setFillColor(cgRGB(1, 1, 1, 0.96))
                drawRoundedRectPath(ctx, rect: pillRect, radius: 46)
                ctx.fillPath()
                ctx.restoreGState()
                ctx.setStrokeColor(cgColor(accent, alpha: 0.88))
                ctx.setLineWidth(7)
                drawRoundedRectPath(ctx, rect: pillRect, radius: 46)
                ctx.strokePath()
                ctx.textPosition = CGPoint(x: -bounds.midX, y: -bounds.midY)
                CTLineDraw(line, ctx)
                ctx.restoreGState()
            }
        }

        if let tag = scene.tagline, !tag.isEmpty {
            let ta = CGFloat(easeOutCubic((tWord - 0.30) / 0.42))
            if ta > 0.01 {
                ctx.saveGState()
                ctx.setAlpha(ta)
                let tw: CGFloat = hasPresenter ? (isVert ? 450 : 350) : 450, th: CGFloat = 58
                let tagCx: CGFloat = hasPresenter ? (isVert ? 720 : 890) : (isVert ? w / 2 : 420)
                let tagCy: CGFloat = hasPresenter ? (isVert ? 1455 : 485) : (isVert ? 1195 : 278)
                let tx: CGFloat = tagCx - tw / 2
                let ty: CGFloat = tagCy - th / 2
                ctx.setFillColor(cgColor(accent))
                drawRoundedRectPath(ctx, rect: CGRect(x: tx, y: ty, width: tw, height: th), radius: 29)
                ctx.fillPath()
                drawStyledText(ctx, text: tag, center: CGPoint(x: tagCx, y: tagCy), fontSize: 30, fillColor: cgRGB(1, 1, 1, 1), shadowAlpha: 0.12)
                ctx.restoreGState()
            }
        }

        if let rep = scene.repeatPrompt, !rep.isEmpty {
            let ra = CGFloat(easeOutCubic((tWord - 1.45) / 0.38))
            if ra > 0.01 {
                let bounce = CGFloat(sin(tGlobal * 6.0) * 4.0)
                ctx.saveGState()
                ctx.setAlpha(ra)
                let rw: CGFloat = hasPresenter ? (isVert ? 480 : 380) : 420, rh: CGFloat = 56
                let repCx: CGFloat = hasPresenter ? (isVert ? w / 2 : 890) : (isVert ? w / 2 : 1320)
                let repCy: CGFloat = hasPresenter ? (isVert ? 360 : 390) : (isVert ? 325 : 278)
                let rx: CGFloat = repCx - rw / 2
                let ry: CGFloat = repCy - rh / 2 + bounce
                ctx.setFillColor(cgRGB(1, 1, 1, 0.94))
                drawRoundedRectPath(ctx, rect: CGRect(x: rx, y: ry, width: rw, height: rh), radius: 28)
                ctx.fillPath()
                ctx.setStrokeColor(cgColor(accent))
                ctx.setLineWidth(4)
                drawRoundedRectPath(ctx, rect: CGRect(x: rx, y: ry, width: rw, height: rh), radius: 28)
                ctx.strokePath()
                drawStyledText(ctx, text: rep, center: CGPoint(x: repCx, y: ry + rh / 2), fontSize: 29, fillColor: cgColor(accent), shadowAlpha: 0)
                ctx.restoreGState()
            }
        }
    }
}

func countingGridRows(_ count: Int) -> [Int] {
    switch count {
    case 1: return [1]
    case 2: return [2]
    case 3: return [3]
    case 4: return [2, 2]
    case 5: return [3, 2]
    case 6: return [3, 3]
    case 7: return [4, 3]
    case 8: return [4, 4]
    case 9: return [3, 3, 3]
    case 10: return [5, 5]
    default:
        let cols = min(5, max(1, Int(ceil(sqrt(Double(count))))))
        var rows = [Int]()
        var rem = count
        while rem > 0 {
            let take = min(cols, rem)
            rows.append(take)
            rem -= take
        }
        return rows
    }
}

func renderCountingCard(_ ctx: CGContext, w: CGFloat, h: CGFloat, scene: RenderScene, headerLabel: String?, tScene: Double, tGlobal: Double) {
    let isVert = h > w
    let accent = scene.accent ?? "#FF3366"
    drawRibbon(ctx, w: w, h: h, items: scene.ribbonItems ?? [], activeIdx: scene.ribbonActiveIndex ?? -1, headerLabel: headerLabel, time: tGlobal)

    let target = max(1, scene.countTarget ?? 1)
    let times = scene.countTimesSec ?? (0..<target).map { 1.1 + Double($0) * 0.52 }
    let shownCount = times.filter { tScene >= $0 }.count
    let celebT = scene.celebrateTimeSec ?? ((times.last ?? 1.5) + 0.35)
    let isCelebrating = tScene >= celebT

    // 1. Number Badge Card (Top on 9:16, Left on 16:9)
    let tPop = (tScene - (scene.popTimeSec ?? 0.12)) / 0.56
    let badgeScale = CGFloat(easeOutBack(tPop, overshoot: 2.0))
    let badgeCenter = CGPoint(x: isVert ? w / 2 : 390, y: isVert ? 1390 : 600)
    if badgeScale > 0.01 {
        let pulse = 1.0 + CGFloat(sin(tGlobal * (isCelebrating ? 6.0 : 3.5)) * (isCelebrating ? 0.04 : 0.022))
        let s = badgeScale * pulse
        ctx.saveGState()
        ctx.translateBy(x: badgeCenter.x, y: badgeCenter.y)
        ctx.scaleBy(x: s, y: s)

        let cw: CGFloat = isVert ? 380 : 440
        let ch: CGFloat = isVert ? 330 : 440
        let cardRect = CGRect(x: -cw / 2, y: -ch / 2, width: cw, height: ch)
        ctx.saveGState()
        ctx.setShadow(offset: CGSize(width: 0, height: -12), blur: 26, color: cgRGB(0, 0, 0, 0.19))
        ctx.setFillColor(cgRGB(1, 1, 1, 0.96))
        drawRoundedRectPath(ctx, rect: cardRect, radius: isVert ? 70 : 86)
        ctx.fillPath()
        ctx.restoreGState()

        ctx.setStrokeColor(cgColor(accent))
        ctx.setLineWidth(isVert ? 13 : 15)
        drawRoundedRectPath(ctx, rect: cardRect.insetBy(dx: 13, dy: 13), radius: isVert ? 60 : 74)
        ctx.strokePath()

        let prim = scene.badgePrimary ?? "\(target)"
        let hasWord = !(scene.badgeSecondary ?? "").isEmpty
        drawStyledText(
            ctx,
            text: prim,
            center: CGPoint(x: 0, y: hasWord ? (isVert ? 26 : 36) : 0),
            fontSize: prim.count > 1 ? (isVert ? 185 : 225) : (isVert ? 210 : 255),
            fillColor: cgColor(accent),
            strokeColor: cgRGB(1, 1, 1, 1),
            strokeWidth: 8,
            shadowOffset: CGSize(width: 0, height: -7),
            shadowAlpha: 0.19
        )
        if let sec = scene.badgeSecondary, !sec.isEmpty {
            drawStyledText(
                ctx,
                text: sec.uppercased(),
                center: CGPoint(x: 0, y: isVert ? -105 : -138),
                fontSize: isVert ? 42 : 50,
                fillColor: cgColor("#1D3557"),
                shadowAlpha: 0.12
            )
        }
        ctx.restoreGState()
    }

    // Tagline pill under the badge card
    if let tag = scene.tagline, !tag.isEmpty {
        let ta = CGFloat(easeOutCubic((tScene - 0.55) / 0.42))
        if ta > 0.01 {
            ctx.saveGState()
            ctx.setAlpha(ta)
            let tw: CGFloat = isVert ? 480 : 440, th: CGFloat = 58
            let tx: CGFloat = badgeCenter.x - tw / 2
            let ty: CGFloat = (isVert ? 1168 : 320) - th / 2
            ctx.setFillColor(cgColor(accent))
            drawRoundedRectPath(ctx, rect: CGRect(x: tx, y: ty, width: tw, height: th), radius: 29)
            ctx.fillPath()
            drawStyledText(ctx, text: tag, center: CGPoint(x: badgeCenter.x, y: ty + th / 2), fontSize: 30, fillColor: cgRGB(1, 1, 1, 1), shadowAlpha: 0.12)
            ctx.restoreGState()
        }
    }

    // 2. Frosted Counting Stage + Pop-in Sprites
    let stageRect: CGRect = isVert
        ? CGRect(x: 64, y: 465, width: w - 128, height: 635)
        : CGRect(x: 685, y: 245, width: 1145, height: 675)

    ctx.saveGState()
    ctx.setShadow(offset: CGSize(width: 0, height: -10), blur: 24, color: cgRGB(0, 0, 0, 0.12))
    ctx.setFillColor(cgRGB(1, 1, 1, 0.62))
    drawRoundedRectPath(ctx, rect: stageRect, radius: 52)
    ctx.fillPath()
    ctx.restoreGState()
    ctx.setStrokeColor(cgRGB(1, 1, 1, 0.92))
    ctx.setLineWidth(5)
    drawRoundedRectPath(ctx, rect: stageRect, radius: 52)
    ctx.strokePath()

    // Live count indicator badge at top-right of stage
    let pillW: CGFloat = 195, pillH: CGFloat = 48
    let pillRect = CGRect(x: stageRect.maxX - pillW - 24, y: stageRect.maxY - pillH - 18, width: pillW, height: pillH)
    ctx.saveGState()
    ctx.setFillColor(cgColor(accent, alpha: 0.92))
    drawRoundedRectPath(ctx, rect: pillRect, radius: 24)
    ctx.fillPath()
    drawStyledText(ctx, text: "Count: \(shownCount) / \(target)", center: CGPoint(x: pillRect.midX, y: pillRect.midY), fontSize: 24, fillColor: cgRGB(1, 1, 1, 1), shadowAlpha: 0)
    ctx.restoreGState()

    // Layout sprites inside stage
    let rows = countingGridRows(target)
    let maxCols = rows.max() ?? 1
    let usableW = stageRect.width - 90
    let usableH = stageRect.height - 115
    let cellW = usableW / CGFloat(maxCols)
    let cellH = usableH / CGFloat(rows.count)
    let spriteDim = min(cellW * 0.80, cellH * 0.78, target == 1 ? 350.0 : 280.0)
    let badgeColors = ["#FF3366", "#FF9F1C", "#2EC4B6", "#3A86FF", "#8338EC"]

    let itemSprites = (scene.sprites ?? []).compactMap { getSprite($0) }
    let fallbackSp = getSprite(scene.sprite)
    if !itemSprites.isEmpty || fallbackSp != nil {
        var idx = 0
        let gridCenterY = stageRect.minY + (stageRect.height - 45) / 2.0
        let totalGridH = CGFloat(rows.count) * cellH
        for (rIdx, colsInRow) in rows.enumerated() {
            let rowY = gridCenterY + totalGridH * 0.5 - (CGFloat(rIdx) + 0.5) * cellH
            let totalRowW = CGFloat(colsInRow) * cellW
            for cIdx in 0..<colsInRow {
                let sp = !itemSprites.isEmpty ? itemSprites[idx % itemSprites.count] : fallbackSp!
                let cx = stageRect.midX - totalRowW * 0.5 + (CGFloat(cIdx) + 0.5) * cellW
                let popT = idx < times.count ? times[idx] : (1.0 + Double(idx) * 0.45)
                let dt = tScene - popT
                if dt >= 0 {
                    let popScale = CGFloat(easeOutBack(dt / 0.36, overshoot: 1.85))
                    let bounce = isCelebrating
                        ? abs(sin((tGlobal - celebT) * 5.2 + Double(idx) * 0.55)) * 22.0
                        : abs(sin(dt * 3.8 + Double(idx) * 0.4)) * 10.0
                    let tilt = isCelebrating
                        ? sin((tGlobal - celebT) * 4.4 + Double(idx) * 0.7) * 0.09
                        : sin(dt * 3.0 + Double(idx)) * 0.04

                    // Burst sparkles on pop-in
                    if dt < 0.55 {
                        let p = dt / 0.55
                        for k in 0..<6 {
                            let a = Double(k) * (.pi / 3.0) + Double(idx) * 0.5
                            let rad = CGFloat(spriteDim * (0.35 + 0.42 * p))
                            let sx = cx + CGFloat(cos(a)) * rad
                            let sy = rowY + CGFloat(sin(a)) * rad
                            drawSparkleStar(ctx, x: sx, y: sy, radius: CGFloat(14.0 * (1.0 - p)), rotation: CGFloat(p * 3.0), color: cgRGB(1, 0.88, 0.25, CGFloat(1.0 - p)))
                        }
                    }

                    drawSpriteCentered(
                        ctx,
                        sprite: sp,
                        center: CGPoint(x: cx, y: rowY + CGFloat(bounce)),
                        maxDim: spriteDim,
                        scaleX: popScale,
                        scaleY: popScale,
                        rotation: CGFloat(tilt)
                    )

                    if !(scene.hideItemNumbers ?? false) {
                        // Number bubble on bottom-right of each sprite
                        let bRad: CGFloat = max(18, min(28, spriteDim * 0.16))
                        let bx = cx + spriteDim * 0.30
                        let by = rowY - spriteDim * 0.28 + CGFloat(bounce * 0.5)
                        let bCol = badgeColors[idx % badgeColors.count]
                        ctx.saveGState()
                        ctx.setShadow(offset: CGSize(width: 0, height: -3), blur: 6, color: cgRGB(0, 0, 0, 0.22))
                        ctx.setFillColor(cgColor(bCol))
                        ctx.fillEllipse(in: CGRect(x: bx - bRad, y: by - bRad, width: bRad * 2, height: bRad * 2))
                        ctx.setStrokeColor(cgRGB(1, 1, 1, 1))
                        ctx.setLineWidth(3)
                        ctx.strokeEllipse(in: CGRect(x: bx - bRad, y: by - bRad, width: bRad * 2, height: bRad * 2))
                        drawStyledText(ctx, text: "\(idx + 1)", center: CGPoint(x: bx, y: by), fontSize: bRad * 1.05, fillColor: cgRGB(1, 1, 1, 1), shadowAlpha: 0)
                        ctx.restoreGState()
                    }
                }
                idx += 1
            }
        }
    }

    // Celebration orbiting sparkles
    if isCelebrating {
        for sIdx in 0..<10 {
            let a = Double(sIdx) * (.pi / 5.0) + tGlobal * 0.85
            let sx = stageRect.midX + CGFloat(cos(a)) * (stageRect.width * 0.44)
            let sy = stageRect.midY + CGFloat(sin(a)) * (stageRect.height * 0.44)
            let tw = CGFloat(0.55 + 0.45 * sin(tGlobal * 6.5 + Double(sIdx)))
            drawSparkleStar(ctx, x: sx, y: sy, radius: 18 * tw, rotation: CGFloat(tGlobal * 2.0 + Double(sIdx)), color: cgRGB(1, 0.90, 0.25, 0.92 * tw))
        }
    }

    // 3. Word Banner & Repeat Prompt
    let tWord = tScene - (scene.wordTimeSec ?? 0.95)
    if tWord >= 0 {
        if let wText = scene.word, !wText.isEmpty {
            let ws = CGFloat(easeOutBack(tWord / 0.50))
            if ws > 0.01 {
                ctx.saveGState()
                ctx.translateBy(x: w / 2, y: isVert ? 360 : 128)
                ctx.scaleBy(x: ws, y: ws)
                let font = loadRoundedFont(size: isVert ? 66 : 80)
                let full = wText.uppercased()
                let ctLine = CTLineCreateWithAttributedString(NSAttributedString(string: full, attributes: [.font: font, .foregroundColor: cgColor("#1D3557")]))
                let bounds = CTLineGetBoundsWithOptions(ctLine, [.useGlyphPathBounds])
                let pw = min(w - 80, max(480, bounds.width + 110))
                let ph: CGFloat = isVert ? 110 : 120
                let pr = CGRect(x: -pw / 2, y: -ph / 2, width: pw, height: ph)
                ctx.saveGState()
                ctx.setShadow(offset: CGSize(width: 0, height: -10), blur: 18, color: cgRGB(0, 0, 0, 0.18))
                ctx.setFillColor(cgRGB(1, 1, 1, 0.96))
                drawRoundedRectPath(ctx, rect: pr, radius: 44)
                ctx.fillPath()
                ctx.restoreGState()
                ctx.setStrokeColor(cgColor(accent, alpha: 0.90))
                ctx.setLineWidth(7)
                drawRoundedRectPath(ctx, rect: pr, radius: 44)
                ctx.strokePath()
                ctx.textPosition = CGPoint(x: -bounds.midX, y: -bounds.midY)
                CTLineDraw(ctLine, ctx)
                ctx.restoreGState()
            }
        }

        if let rep = scene.repeatPrompt, !rep.isEmpty {
            let ra = CGFloat(easeOutCubic((tScene - celebT) / 0.35))
            if ra > 0.01 {
                let bounce = CGFloat(sin(tGlobal * 6.0) * 4.0)
                ctx.saveGState()
                ctx.setAlpha(ra)
                let rw: CGFloat = isVert ? 460 : 440, rh: CGFloat = 54
                let rx: CGFloat = (isVert ? w / 2 : badgeCenter.x) - rw / 2
                let ry: CGFloat = (isVert ? 235 : 230) - rh / 2 + bounce
                ctx.setFillColor(cgRGB(1, 1, 1, 0.96))
                drawRoundedRectPath(ctx, rect: CGRect(x: rx, y: ry, width: rw, height: rh), radius: 27)
                ctx.fillPath()
                ctx.setStrokeColor(cgColor(accent))
                ctx.setLineWidth(4)
                drawRoundedRectPath(ctx, rect: CGRect(x: rx, y: ry, width: rw, height: rh), radius: 27)
                ctx.strokePath()
                drawStyledText(ctx, text: rep, center: CGPoint(x: rx + rw / 2, y: ry + rh / 2), fontSize: 29, fillColor: cgColor("#1D3557"), shadowAlpha: 0)
                ctx.restoreGState()
            }
        }
    }
}

func renderRhymeStanza(_ ctx: CGContext, w: CGFloat, h: CGFloat, scene: RenderScene, tScene: Double, tGlobal: Double) {
    let isVert = h > w
    let accent = scene.accent ?? "#FFD166"

    // 1. Animated Actors on stage
    for (idx, act) in (scene.actors ?? []).enumerated() {
        if let sp = getSprite(act.sprite) {
            let ph = act.phase ?? Double(idx) * 1.1
            let enter = CGFloat(springBounce((tScene - 0.15 - Double(idx) * 0.1) / 0.75))
            let anim = act.anim ?? "float"
            var dy = 0.0, rot = 0.0
            if anim == "bounce" {
                dy = abs(sin(tGlobal * 4.2 + ph)) * 30.0
                rot = sin(tGlobal * 3.4 + ph) * 0.07
            } else if anim == "sway" {
                dy = sin(tGlobal * 2.5 + ph) * 14.0
                rot = sin(tGlobal * 2.2 + ph) * 0.10
            } else {
                dy = sin(tGlobal * 2.8 + ph) * 20.0
                rot = sin(tGlobal * 2.0 + ph) * 0.05
            }
            let cx = CGFloat(act.nx) * w
            let cy = CGFloat(act.ny) * h + CGFloat(dy)
            let md = CGFloat(act.size) * min(w, h)
            if enter > 0.01 {
                drawSpriteCentered(ctx, sprite: sp, center: CGPoint(x: cx, y: cy), maxDim: md, scaleX: enter, scaleY: enter, rotation: CGFloat(rot))
            }
        }
    }

    // 2. Karaoke Word-by-Word Lyrics Card
    let lines = scene.stanzaLines ?? []
    let timings = scene.wordTimings ?? []
    guard !lines.isEmpty else { return }

    let cardW = isVert ? (w - 84) : min(1460, w - 180)
    let lineH: CGFloat = isVert ? 74 : 86
    let cardH = CGFloat(lines.count) * lineH + 64
    let cardCenterY: CGFloat = isVert ? 460 : 210
    let cardRect = CGRect(x: (w - cardW) / 2, y: cardCenterY - cardH / 2, width: cardW, height: cardH)

    let isNight = (scene.skyTheme == "night")
    ctx.saveGState()
    ctx.setShadow(offset: CGSize(width: 0, height: -10), blur: 24, color: cgRGB(0, 0, 0, 0.25))
    ctx.setFillColor(isNight ? cgRGB(0.08, 0.12, 0.28, 0.86) : cgRGB(1, 1, 1, 0.92))
    drawRoundedRectPath(ctx, rect: cardRect, radius: 38)
    ctx.fillPath()
    ctx.restoreGState()

    ctx.setStrokeColor(cgColor(accent, alpha: 0.9))
    ctx.setLineWidth(5)
    drawRoundedRectPath(ctx, rect: cardRect, radius: 38)
    ctx.strokePath()

    // Group wordTimings by lineIndex if available, otherwise render lines cleanly
    let font = loadRoundedFont(size: isVert ? 46 : 54)
    let baseColor = isNight ? cgRGB(0.92, 0.95, 1.0, 0.88) : cgColor("#1D3557")
    let activeColor = cgColor(accent)
    let spokenColor = isNight ? cgRGB(1, 1, 1, 1.0) : cgColor("#2A9D8F")

    for (lIdx, lineText) in lines.enumerated() {
        let ly = cardCenterY + CGFloat(lines.count - 1) * lineH * 0.5 - CGFloat(lIdx) * lineH
        let lineWords = timings.filter { ($0.lineIndex ?? 0) == lIdx }
        if lineWords.isEmpty {
            drawStyledText(ctx, text: lineText, center: CGPoint(x: w / 2, y: ly), fontSize: isVert ? 46 : 54, fillColor: baseColor, shadowAlpha: 0.12)
        } else {
            let mStr = NSMutableAttributedString()
            for (wi, wt) in lineWords.enumerated() {
                let isCurrent = tScene >= wt.startSec && tScene <= wt.endSec
                let isPast = tScene > wt.endSec
                let col = isCurrent ? activeColor : (isPast ? spokenColor : baseColor)
                let txt = wi < lineWords.count - 1 ? "\(wt.word) " : wt.word
                mStr.append(NSAttributedString(string: txt, attributes: [.font: font, .foregroundColor: col]))
            }
            let ctLine = CTLineCreateWithAttributedString(mStr)
            let bounds = CTLineGetBoundsWithOptions(ctLine, [.useGlyphPathBounds])
            ctx.saveGState()
            ctx.textPosition = CGPoint(x: w / 2 - bounds.midX, y: ly - bounds.midY)
            CTLineDraw(ctLine, ctx)
            ctx.restoreGState()
        }
    }
}

func renderQuizReveal(_ ctx: CGContext, w: CGFloat, h: CGFloat, scene: RenderScene, tScene: Double, tGlobal: Double) {
    let isVert = h > w
    let accent = scene.accent ?? "#FF9F1C"
    let revealT = scene.revealTimeSec ?? (scene.durationSec * 0.62)
    let revealed = tScene >= revealT

    let isDark = (scene.skyTheme == "night" || scene.skyTheme == "dark" || scene.skyTheme == "tech")
    if let q = scene.question {
        drawStyledText(
            ctx,
            text: q,
            center: CGPoint(x: w / 2, y: isVert ? 1580 : 910),
            fontSize: isVert ? 58 : 72,
            fillColor: isDark ? cgRGB(1, 1, 1, 1) : cgColor("#1D3557"),
            strokeColor: isDark ? cgColor("#0F172A") : cgRGB(1, 1, 1, 1),
            strokeWidth: 10,
            shadowAlpha: 0.2
        )
    }

    // Optional prompt sprites to count during quiz!
    let qSprites = (scene.questionSprites ?? []).compactMap { getSprite($0) }
    if !qSprites.isEmpty {
        let count = qSprites.count
        let spX: CGFloat = isVert ? min(130.0, (w - 140.0) / CGFloat(count)) : min(155.0, (w - 360.0) / CGFloat(count))
        let sx0 = w / 2 - spX * CGFloat(count - 1) / 2.0
        let sy: CGFloat = isVert ? 1310 : 715
        for (i, sp) in qSprites.enumerated() {
            let pop = CGFloat(easeOutBack((tScene - 0.25 - Double(i) * 0.14) / 0.35))
            let bob = abs(sin(tGlobal * 4.0 + Double(i) * 0.7)) * 12.0
            if pop > 0.01 {
                drawSpriteCentered(ctx, sprite: sp, center: CGPoint(x: sx0 + CGFloat(i) * spX, y: sy + CGFloat(bob)), maxDim: isVert ? 118 : 135, scaleX: pop, scaleY: pop, rotation: CGFloat(sin(tGlobal * 2.5 + Double(i)) * 0.06))
            }
        }
    }

    let choices = scene.choices ?? []
    let count = max(1, choices.count)
    let spX: CGFloat = isVert ? min(320, (w - 140) / CGFloat(count)) : min(480, (w - 260) / CGFloat(count))
    let sx0 = w / 2 - spX * CGFloat(count - 1) / 2.0
    let hasQSprites = !qSprites.isEmpty

    for (idx, ch) in choices.enumerated() {
        let cx = sx0 + CGFloat(idx) * spX
        let cy: CGFloat = isVert ? (hasQSprites ? 840 : 940) : (hasQSprites ? 405 : 490)
        let bob = (!revealed || ch.correct) ? abs(sin(tGlobal * 4.5 + Double(idx))) * 20.0 : 0.0
        var scale: CGFloat = 1.0
        if revealed {
            scale = ch.correct ? CGFloat(1.18 + 0.05 * sin(tGlobal * 7.0)) : 0.72
        }
        if let bTxt = ch.badgeText, !bTxt.isEmpty {
            let cw: CGFloat = isVert ? 220 : 260, chH: CGFloat = isVert ? 220 : 250
            ctx.saveGState()
            ctx.translateBy(x: cx, y: cy + CGFloat(bob))
            ctx.scaleBy(x: scale, y: scale)
            let rect = CGRect(x: -cw / 2, y: -chH / 2, width: cw, height: chH)
            ctx.setShadow(offset: CGSize(width: 0, height: -10), blur: 20, color: cgRGB(0, 0, 0, 0.18))
            ctx.setFillColor(revealed && ch.correct ? cgColor(accent) : cgRGB(1, 1, 1, 0.95))
            drawRoundedRectPath(ctx, rect: rect, radius: 48)
            ctx.fillPath()
            ctx.setStrokeColor(revealed && ch.correct ? cgRGB(1, 1, 1, 1) : cgColor(accent))
            ctx.setLineWidth(10)
            drawRoundedRectPath(ctx, rect: rect, radius: 48)
            ctx.strokePath()
            drawStyledText(ctx, text: bTxt, center: .zero, fontSize: isVert ? 120 : 140, fillColor: revealed && ch.correct ? cgRGB(1, 1, 1, 1) : cgColor("#1D3557"), shadowAlpha: 0.12)
            ctx.restoreGState()
        } else if let sp = getSprite(ch.sprite) {
            drawSpriteCentered(ctx, sprite: sp, center: CGPoint(x: cx, y: cy + CGFloat(bob)), maxDim: isVert ? 270 : 340, scaleX: scale, scaleY: scale, rotation: ch.correct && revealed ? CGFloat(sin(tGlobal * 5.0) * 0.08) : 0)
        }
        if revealed && ch.correct {
            drawStyledText(ctx, text: "\(ch.label)!", center: CGPoint(x: cx, y: cy - (isVert ? 200 : 220)), fontSize: isVert ? 58 : 70, fillColor: cgColor(accent), strokeColor: cgRGB(1, 1, 1, 1), strokeWidth: 9, shadowAlpha: 0.2)
        }
    }
}

func renderOutro(_ ctx: CGContext, w: CGFloat, h: CGFloat, scene: RenderScene, tScene: Double, tGlobal: Double) {
    let isVert = h > w
    let confettiColors = ["#FF3366", "#FF9F1C", "#2EC4B6", "#3A86FF", "#8338EC", "#FFBE0B"]
    for i in 0..<40 {
        let seed = Double(i) * 137.5
        let x = CGFloat((seed * 19.0 + sin(tGlobal * 1.5 + seed) * 45.0).truncatingRemainder(dividingBy: Double(w)))
        let fall = (tGlobal * (150.0 + Double(i % 5) * 35.0) + seed * 7.0).truncatingRemainder(dividingBy: Double(h + 80))
        ctx.saveGState()
        ctx.translateBy(x: x < 0 ? x + w : x, y: h + 40 - CGFloat(fall))
        ctx.rotate(by: CGFloat(tGlobal * 3.0 + seed))
        ctx.setFillColor(cgColor(confettiColors[i % confettiColors.count], alpha: 0.88))
        ctx.fill(CGRect(x: -10, y: -6, width: 20, height: 12))
        ctx.restoreGState()
    }

    let lines = scene.titleLines ?? ["HOORAY!"]
    let s = CGFloat(easeOutBack(tScene / 0.65))
    if s > 0.01 {
        ctx.saveGState()
        ctx.translateBy(x: w / 2, y: isVert ? 1380 : h * 0.68)
        ctx.scaleBy(x: s, y: s)
        for (idx, line) in lines.enumerated() {
            let fs: CGFloat = idx == 0 ? (isVert ? 116 : 122) : (isVert ? 64 : 64)
            let yOff: CGFloat = idx == 0 ? 75 : -50
            drawStyledText(ctx, text: line, center: CGPoint(x: 0, y: yOff), fontSize: fs, fillColor: idx == 0 ? cgColor("#FF3366") : cgColor("#1D3557"), strokeColor: cgRGB(1, 1, 1, 1), strokeWidth: idx == 0 ? 14 : 9, shadowOffset: CGSize(width: 0, height: -7), shadowAlpha: 0.22)
        }
        ctx.restoreGState()
    }

    if let cta = scene.ctaText, !cta.isEmpty {
        let a = CGFloat(easeOutCubic((tScene - 0.5) / 0.45))
        if a > 0.01 {
            let pulse = 1.0 + CGFloat(sin(tGlobal * 5.0) * 0.03)
            ctx.saveGState()
            ctx.setAlpha(a)
            ctx.translateBy(x: w / 2, y: isVert ? 1050 : h * 0.43)
            ctx.scaleBy(x: pulse, y: pulse)
            let rect = CGRect(x: -370, y: -44, width: 740, height: 88)
            ctx.setFillColor(cgColor("#FF0000"))
            drawRoundedRectPath(ctx, rect: rect, radius: 44)
            ctx.fillPath()
            ctx.setStrokeColor(cgRGB(1, 1, 1, 1))
            ctx.setLineWidth(6)
            drawRoundedRectPath(ctx, rect: rect, radius: 44)
            ctx.strokePath()
            drawStyledText(ctx, text: cta, center: .zero, fontSize: 38, fillColor: cgRGB(1, 1, 1, 1), shadowAlpha: 0.14)
            ctx.restoreGState()
        }
    }

    let parade = (scene.paradeSprites ?? []).compactMap { getSprite($0) }
    if !parade.isEmpty {
        let maxShow = isVert ? min(4, parade.count) : min(8, parade.count)
        let spX: CGFloat = isVert ? 235 : min(230.0, (w - 220.0) / CGFloat(maxShow))
        let sx0 = w / 2 - spX * CGFloat(maxShow - 1) / 2.0
        for idx in 0..<maxShow {
            let bob = abs(sin(tGlobal * 5.2 + Double(idx) * 0.8)) * 32.0
            let tilt = sin(tGlobal * 4.2 + Double(idx)) * 0.1
            drawSpriteCentered(ctx, sprite: parade[idx], center: CGPoint(x: sx0 + CGFloat(idx) * spX, y: (isVert ? 530 : 265) + CGFloat(bob)), maxDim: isVert ? 220 : 220, scaleX: 1, scaleY: 1, rotation: CGFloat(tilt))
        }
    }
}

// MARK: - Main Render Loop
guard CommandLine.arguments.count >= 2 else {
    fputs("Usage: render_episode <timeline_render.json>\n", stderr)
    exit(1)
}

let manifest = try JSONDecoder().decode(RenderManifest.self, from: Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[1])))
if let fn = manifest.fontName, !fn.isEmpty { gFontName = fn }
let w = manifest.width, h = manifest.height, fps = manifest.fps
let totalFrames = Int(round(manifest.totalDurationSec * Double(fps)))
let bytesPerRow = w * 4
var buffer = [UInt8](repeating: 0, count: h * bytesPerRow)
let cs = CGColorSpaceCreateDeviceRGB()
guard let ctx = CGContext(data: &buffer, width: w, height: h, bitsPerComponent: 8, bytesPerRow: bytesPerRow, space: cs, bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue) else { exit(1) }

let stdoutHandle = FileHandle.standardOutput
var sceneIdx = 0
for frame in 0..<totalFrames {
    let tGlobal = Double(frame) / Double(fps)
    while sceneIdx + 1 < manifest.scenes.count && tGlobal >= manifest.scenes[sceneIdx + 1].startSec { sceneIdx += 1 }
    let scene = manifest.scenes[sceneIdx]
    let tScene = tGlobal - scene.startSec
    ctx.clear(CGRect(x: 0, y: 0, width: w, height: h))

    drawBackdrop(ctx, w: CGFloat(w), h: CGFloat(h), scene: scene, tGlobal: tGlobal)

    switch scene.kind {
    case "intro":
        renderIntro(ctx, w: CGFloat(w), h: CGFloat(h), scene: scene, tScene: tScene, tGlobal: tGlobal)
    case "flashcard":
        renderFlashcard(ctx, w: CGFloat(w), h: CGFloat(h), scene: scene, headerLabel: manifest.headerLabel, tScene: tScene, tGlobal: tGlobal)
    case "counting_card", "grid_card":
        renderCountingCard(ctx, w: CGFloat(w), h: CGFloat(h), scene: scene, headerLabel: manifest.headerLabel, tScene: tScene, tGlobal: tGlobal)
    case "rhyme_stanza":
        renderRhymeStanza(ctx, w: CGFloat(w), h: CGFloat(h), scene: scene, tScene: tScene, tGlobal: tGlobal)
    case "quiz_reveal":
        renderQuizReveal(ctx, w: CGFloat(w), h: CGFloat(h), scene: scene, tScene: tScene, tGlobal: tGlobal)
    case "outro":
        renderOutro(ctx, w: CGFloat(w), h: CGFloat(h), scene: scene, tScene: tScene, tGlobal: tGlobal)
    default:
        break
    }

    let fadeDur = 0.16
    if tScene < fadeDur {
        ctx.setFillColor(cgRGB(1, 1, 1, CGFloat(1.0 - tScene / fadeDur) * 0.40))
        ctx.fill(CGRect(x: 0, y: 0, width: w, height: h))
    } else if scene.durationSec - tScene < fadeDur && sceneIdx < manifest.scenes.count - 1 {
        ctx.setFillColor(cgRGB(1, 1, 1, CGFloat(1.0 - (scene.durationSec - tScene) / fadeDur) * 0.40))
        ctx.fill(CGRect(x: 0, y: 0, width: w, height: h))
    }

    buffer.withUnsafeBytes { stdoutHandle.write(Data($0)) }
}
fputs("Render complete: \(totalFrames) frames (\(w)x\(h)).\n", stderr)
