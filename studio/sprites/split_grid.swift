import Foundation
import AppKit
import CoreGraphics

// Usage: split_grid <input.jpg> <out1.png> <out2.png> <out3.png> <out4.png>
guard CommandLine.arguments.count >= 6 else {
    fputs("Usage: split_grid <input> <tl.png> <tr.png> <bl.png> <br.png>\n", stderr)
    exit(1)
}

let inPath = CommandLine.arguments[1]
let outs = Array(CommandLine.arguments[2..<6])

guard let nsImg = NSImage(contentsOfFile: inPath),
      let cgImg = nsImg.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
    fputs("Failed to load image: \(inPath)\n", stderr)
    exit(1)
}

let w = cgImg.width
let h = cgImg.height
let bytesPerRow = w * 4
var pixels = [UInt8](repeating: 0, count: h * bytesPerRow)
let colorSpace = CGColorSpaceCreateDeviceRGB()
guard let ctx = CGContext(
    data: &pixels,
    width: w,
    height: h,
    bitsPerComponent: 8,
    bytesPerRow: bytesPerRow,
    space: colorSpace,
    bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue | CGBitmapInfo.byteOrder32Big.rawValue
) else {
    exit(1)
}
ctx.draw(cgImg, in: CGRect(x: 0, y: 0, width: w, height: h))

func isBg(_ idx4: Int) -> Bool {
    return pixels[idx4] > 235 && pixels[idx4 + 1] > 235 && pixels[idx4 + 2] > 235
}

// Find vertical split near w/2 with fewest non-bg pixels
var bestX = w / 2
var bestXScore = Int.max
for x in (w * 38 / 100)...(w * 62 / 100) {
    var score = 0
    for y in 0..<h {
        if !isBg((y * w + x) * 4) { score += 1 }
    }
    // Slight preference for center when tied
    let penalty = abs(x - w / 2) / 20
    if score + penalty < bestXScore {
        bestXScore = score + penalty
        bestX = x
    }
}

// Find horizontal split near h/2 with fewest non-bg pixels
var bestY = h / 2
var bestYScore = Int.max
for y in (h * 38 / 100)...(h * 62 / 100) {
    var score = 0
    for x in 0..<w {
        if !isBg((y * w + x) * 4) { score += 1 }
    }
    let penalty = abs(y - h / 2) / 20
    if score + penalty < bestYScore {
        bestYScore = score + penalty
        bestY = y
    }
}

print("Split \(inPath) at x=\(bestX), y=\(bestY) (xScore=\(bestXScore), yScore=\(bestYScore))")

let rects = [
    CGRect(x: 0, y: 0, width: bestX, height: bestY),                   // top-left
    CGRect(x: bestX, y: 0, width: w - bestX, height: bestY),           // top-right
    CGRect(x: 0, y: bestY, width: bestX, height: h - bestY),           // bottom-left
    CGRect(x: bestX, y: bestY, width: w - bestX, height: h - bestY)    // bottom-right
]

let tmpDir = NSTemporaryDirectory()
let selfDir = URL(fileURLWithPath: CommandLine.arguments[0]).deletingLastPathComponent()
let extractor = selfDir.appendingPathComponent("extract_sprite").path

for (i, rect) in rects.enumerated() {
    guard let sub = cgImg.cropping(to: rect) else { continue }
    let tmpPath = "\(tmpDir)/tile_\(UUID().uuidString)_\(i).png"
    let rep = NSBitmapImageRep(cgImage: sub)
    if let data = rep.representation(using: .png, properties: [:]) {
        try data.write(to: URL(fileURLWithPath: tmpPath))
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: extractor)
        proc.arguments = [tmpPath, outs[i]]
        try proc.run()
        proc.waitUntilExit()
        try? FileManager.default.removeItem(atPath: tmpPath)
    }
}
