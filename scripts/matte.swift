// matte <video> fg|person W H   -> raw 8-bit gray frames on stdout (white = the person)
// matte focus img1 img2 ...     -> one line per image: "face|look x0 y0 x1 y1" (shares, top-left origin)
import Foundation
import AVFoundation
import Vision
import CoreImage
import ImageIO
let a = CommandLine.arguments
func err(_ s: String) -> Never { FileHandle.standardError.write((s+"\n").data(using: .utf8)!); exit(1) }
if a.count < 3 { err("usage: matte <video> fg|person W H | matte focus images...") }
if a[1] == "focus" {
  for p in a[2...] {
    guard let src = CGImageSourceCreateWithURL(URL(fileURLWithPath: p) as CFURL, nil), let im = CGImageSourceCreateImageAtIndex(src, 0, nil) else { print("look 0 0 1 1"); continue }
    let h = VNImageRequestHandler(cgImage: im, options: [:]); let f = VNDetectFaceRectanglesRequest(); let s = VNGenerateAttentionBasedSaliencyImageRequest()
    try? h.perform([f, s])
    var r = CGRect.null; var kind = "look"
    let big = (f.results ?? []).map { $0.boundingBox }.filter { $0.height > 0.05 }
    if let m = big.map({ $0.height }).max() { kind = "face"; for b in big where b.height > m*0.5 { r = r.union(b) } }
    else { for o in s.results?.first?.salientObjects ?? [] { r = r.union(o.boundingBox) } }
    if r.isNull { r = CGRect(x: 0.2, y: 0.2, width: 0.6, height: 0.6) }
    print(String(format: "%@ %.3f %.3f %.3f %.3f", kind, r.minX, 1-r.maxY, r.maxX, 1-r.minY))
  }
  exit(0)
}
if a.count < 5 { err("need W H") }
let asset = AVURLAsset(url: URL(fileURLWithPath: a[1]))
guard let track = asset.tracks(withMediaType: .video).first, let rd = try? AVAssetReader(asset: asset) else { err("cannot open video") }
let out = AVAssetReaderTrackOutput(track: track, outputSettings: [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA])
rd.add(out); rd.startReading()
let W = Int(a[3])!, H = Int(a[4])!, ctx = CIContext()
var buf = [UInt8](repeating: 0, count: W*H)
let req = VNGeneratePersonSegmentationRequest(); req.qualityLevel = a[2] == "person" ? .accurate : .balanced; req.outputPixelFormat = kCVPixelFormatType_OneComponent8
func emit(_ pb: CVPixelBuffer) {
  var im = CIImage(cvPixelBuffer: pb)
  im = im.transformed(by: CGAffineTransform(scaleX: CGFloat(W)/im.extent.width, y: CGFloat(H)/im.extent.height))
  ctx.render(im, toBitmap: &buf, rowBytes: W, bounds: CGRect(x:0,y:0,width:W,height:H), format: .R8, colorSpace: nil)
}
// keep only the cut-out objects that contain the person, so a lamp or guitar found as its own object is dropped
func pick(_ m: VNInstanceMaskObservation, _ person: CVPixelBuffer?) -> IndexSet {
  guard let p = person, m.allInstances.count > 1 else { return m.allInstances }
  let l = m.instanceMask
  CVPixelBufferLockBaseAddress(l, .readOnly); CVPixelBufferLockBaseAddress(p, .readOnly)
  defer { CVPixelBufferUnlockBaseAddress(l, .readOnly); CVPixelBufferUnlockBaseAddress(p, .readOnly) }
  let lw = CVPixelBufferGetWidth(l), lh = CVPixelBufferGetHeight(l), lr = CVPixelBufferGetBytesPerRow(l)
  let pw = CVPixelBufferGetWidth(p), ph = CVPixelBufferGetHeight(p), pr = CVPixelBufferGetBytesPerRow(p)
  let lb = CVPixelBufferGetBaseAddress(l)!.assumingMemoryBound(to: UInt8.self), pb = CVPixelBufferGetBaseAddress(p)!.assumingMemoryBound(to: UInt8.self)
  var hit = [Int](repeating: 0, count: 256), all = hit
  for y in stride(from: 0, to: lh, by: 2) { for x in stride(from: 0, to: lw, by: 2) {
    let i = Int(lb[y*lr+x]); if i == 0 { continue }
    all[i] += 1; if pb[(y*ph/lh)*pr + x*pw/lw] > 128 { hit[i] += 1 } } }
  let top = m.allInstances.map { hit[$0] }.max() ?? 0
  if top == 0 { return m.allInstances }
  return IndexSet(m.allInstances.filter { hit[$0] == top || (hit[$0] > top/20 && Double(hit[$0]) > 0.25*Double(all[$0])) })
}
var n = 0
while let s = out.copyNextSampleBuffer() {
  guard let pb = CMSampleBufferGetImageBuffer(s) else { continue }
  autoreleasepool {
    let h = VNImageRequestHandler(cvPixelBuffer: pb, options: [:])
    for i in 0..<buf.count { buf[i] = 0 }
    try? h.perform([req]); let person = req.results?.first?.pixelBuffer
    if a[2] == "person" { if let m = person { emit(m) } } else {
      let q = VNGenerateForegroundInstanceMaskRequest(); try? h.perform([q])
      if let m = q.results?.first, let p = try? m.generateScaledMaskForImage(forInstances: pick(m, person), from: h) { emit(p) }
    }
    FileHandle.standardOutput.write(Data(buf))
  }
  n += 1
}
FileHandle.standardError.write("frames \(n)\n".data(using: .utf8)!)
