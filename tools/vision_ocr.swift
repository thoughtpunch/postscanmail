// OCR a PDF (or image) with Apple's Vision framework. Prints page text separated by form feeds.
// Build: swiftc -O -o tools/bin/vision_ocr tools/vision_ocr.swift
import Foundation
import PDFKit
import Vision
import AppKit

func recognize(_ cg: CGImage) -> String {
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    req.usesLanguageCorrection = true
    req.recognitionLanguages = ["en-US"]
    let handler = VNImageRequestHandler(cgImage: cg, options: [:])
    do { try handler.perform([req]) } catch { return "" }
    let obs = (req.results ?? [])
    // Sort top-to-bottom, then left-to-right (Vision coords have origin bottom-left).
    let sorted = obs.sorted { a, b in
        let ay = a.boundingBox.midY, by = b.boundingBox.midY
        if abs(ay - by) > 0.008 { return ay > by }
        return a.boundingBox.minX < b.boundingBox.minX
    }
    return sorted.compactMap { $0.topCandidates(1).first?.string }.joined(separator: "\n")
}

func render(page: PDFPage, dpi: CGFloat) -> CGImage? {
    let bounds = page.bounds(for: .mediaBox)
    let scale = dpi / 72.0
    let w = Int(bounds.width * scale), h = Int(bounds.height * scale)
    guard let ctx = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0,
                              space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else { return nil }
    ctx.setFillColor(CGColor.white); ctx.fill(CGRect(x: 0, y: 0, width: w, height: h))
    ctx.scaleBy(x: scale, y: scale)
    ctx.translateBy(x: -bounds.minX, y: -bounds.minY)
    page.draw(with: .mediaBox, to: ctx)
    return ctx.makeImage()
}

let args = CommandLine.arguments
guard args.count >= 2 else { FileHandle.standardError.write("usage: vision_ocr <file.pdf|image> [dpi]\n".data(using: .utf8)!); exit(2) }
let path = args[1]
let dpi: CGFloat = args.count > 2 ? CGFloat(Double(args[2]) ?? 250) : 250
let url = URL(fileURLWithPath: path)
var pages: [String] = []
if path.lowercased().hasSuffix(".pdf") {
    guard let doc = PDFDocument(url: url) else { FileHandle.standardError.write("cannot open PDF\n".data(using: .utf8)!); exit(1) }
    for i in 0..<doc.pageCount {
        guard let p = doc.page(at: i), let img = render(page: p, dpi: dpi) else { pages.append(""); continue }
        pages.append(recognize(img))
    }
} else {
    guard let ns = NSImage(contentsOf: url), let cg = ns.cgImage(forProposedRect: nil, context: nil, hints: nil) else { exit(1) }
    pages.append(recognize(cg))
}
print(pages.joined(separator: "\u{0C}"))
