import Foundation
import AppKit
import CoreGraphics

// Usage: extract_sprite <input.jpg> <output.png>
guard CommandLine.arguments.count >= 3 else {
    fputs("Usage: extract_sprite <input> <output.png>\n", stderr)
    exit(1)
}

let inPath = CommandLine.arguments[1]
let outPath = CommandLine.arguments[2]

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
    fputs("Failed to create CGContext\n", stderr)
    exit(1)
}

ctx.draw(cgImg, in: CGRect(x: 0, y: 0, width: w, height: h))

// Estimate background color from 4 corners
func cornerColor() -> (Int, Int, Int) {
    let corners = [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]
    var sr = 0, sg = 0, sb = 0
    for (cx, cy) in corners {
        let idx = (cy * w + cx) * 4
        sr += Int(pixels[idx])
        sg += Int(pixels[idx + 1])
        sb += Int(pixels[idx + 2])
    }
    return (sr / 4, sg / 4, sb / 4)
}

let (bgR, bgG, bgB) = cornerColor()

// Flood-fill from all border pixels where color is close to background
var bgMask = [Bool](repeating: false, count: w * h)
var queue = [Int]()
queue.reserveCapacity(w * 4)

@inline(__always)
func isNearBg(_ idx4: Int, threshold: Int) -> Bool {
    let dr = abs(Int(pixels[idx4]) - bgR)
    let dg = abs(Int(pixels[idx4 + 1]) - bgG)
    let db = abs(Int(pixels[idx4 + 2]) - bgB)
    return max(dr, max(dg, db)) <= threshold
}

for x in 0..<w {
    let top = x
    let bot = (h - 1) * w + x
    if isNearBg(top * 4, threshold: 28) { bgMask[top] = true; queue.append(top) }
    if !bgMask[bot] && isNearBg(bot * 4, threshold: 28) { bgMask[bot] = true; queue.append(bot) }
}
for y in 0..<h {
    let left = y * w
    let right = y * w + (w - 1)
    if !bgMask[left] && isNearBg(left * 4, threshold: 28) { bgMask[left] = true; queue.append(left) }
    if !bgMask[right] && isNearBg(right * 4, threshold: 28) { bgMask[right] = true; queue.append(right) }
}

var head = 0
while head < queue.count {
    let p = queue[head]
    head += 1
    let x = p % w
    let y = p / w
    if x > 0 {
        let n = p - 1
        if !bgMask[n] && isNearBg(n * 4, threshold: 24) { bgMask[n] = true; queue.append(n) }
    }
    if x + 1 < w {
        let n = p + 1
        if !bgMask[n] && isNearBg(n * 4, threshold: 24) { bgMask[n] = true; queue.append(n) }
    }
    if y > 0 {
        let n = p - w
        if !bgMask[n] && isNearBg(n * 4, threshold: 24) { bgMask[n] = true; queue.append(n) }
    }
    if y + 1 < h {
        let n = p + w
        if !bgMask[n] && isNearBg(n * 4, threshold: 24) { bgMask[n] = true; queue.append(n) }
    }
}

// Also compute distance-to-bg for 2px soft edge feathering + color decontamination
var edgeAlpha = [UInt8](repeating: 255, count: w * h)
for p in 0..<(w * h) {
    if bgMask[p] {
        edgeAlpha[p] = 0
        continue
    }
    let x = p % w
    let y = p / w
    var touchesBg = false
    for dy in -1...1 {
        for dx in -1...1 {
            let nx = x + dx, ny = y + dy
            if nx >= 0 && nx < w && ny >= 0 && ny < h && bgMask[ny * w + nx] {
                touchesBg = true
                break
            }
        }
        if touchesBg { break }
    }
    if touchesBg {
        let idx4 = p * 4
        let dr = abs(Int(pixels[idx4]) - bgR)
        let dg = abs(Int(pixels[idx4 + 1]) - bgG)
        let db = abs(Int(pixels[idx4 + 2]) - bgB)
        let dist = max(dr, max(dg, db))
        // Smooth ramp from dist 12..55 -> alpha 0..255
        let a = max(0.0, min(1.0, Double(dist - 12) / 43.0))
        edgeAlpha[p] = UInt8(a * 255.0)
    }
}

// Find tight bounding box of non-transparent pixels
var minX = w, minY = h, maxX = -1, maxY = -1
for y in 0..<h {
    for x in 0..<w {
        let p = y * w + x
        let a = edgeAlpha[p]
        let idx4 = p * 4
        if a == 0 {
            pixels[idx4] = 0
            pixels[idx4 + 1] = 0
            pixels[idx4 + 2] = 0
            pixels[idx4 + 3] = 0
        } else {
            if a < 255 {
                // Un-premultiply white matte halo slightly and re-premultiply
                let af = Double(a) / 255.0
                let r = max(0.0, min(255.0, (Double(pixels[idx4]) - (1.0 - af) * Double(bgR)) / max(0.08, af)))
                let g = max(0.0, min(255.0, (Double(pixels[idx4 + 1]) - (1.0 - af) * Double(bgG)) / max(0.08, af)))
                let b = max(0.0, min(255.0, (Double(pixels[idx4 + 2]) - (1.0 - af) * Double(bgB)) / max(0.08, af)))
                pixels[idx4] = UInt8(r * af)
                pixels[idx4 + 1] = UInt8(g * af)
                pixels[idx4 + 2] = UInt8(b * af)
                pixels[idx4 + 3] = a
            }
            if a > 10 {
                if x < minX { minX = x }
                if y < minY { minY = y }
                if x > maxX { maxX = x }
                if y > maxY { maxY = y }
            }
        }
    }
}

guard maxX >= minX && maxY >= minY else {
    fputs("No foreground found in \(inPath)\n", stderr)
    exit(1)
}

let pad = 16
minX = max(0, minX - pad)
minY = max(0, minY - pad)
maxX = min(w - 1, maxX + pad)
maxY = min(h - 1, maxY + pad)

guard let fullOut = ctx.makeImage(),
      let cropped = fullOut.cropping(to: CGRect(x: minX, y: minY, width: maxX - minX + 1, height: maxY - minY + 1)) else {
    fputs("Failed to crop\n", stderr)
    exit(1)
}

let rep = NSBitmapImageRep(cgImage: cropped)
guard let pngData = rep.representation(using: .png, properties: [:]) else {
    fputs("Failed to encode PNG\n", stderr)
    exit(1)
}
try pngData.write(to: URL(fileURLWithPath: outPath))
print("Saved sprite \(cropped.width)x\(cropped.height) -> \(outPath)")
