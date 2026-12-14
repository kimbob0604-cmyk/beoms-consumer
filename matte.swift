import Vision
import CoreImage
import Foundation
let ctx = CIContext()
for a in CommandLine.arguments.dropFirst() {
  let u = URL(fileURLWithPath: a)
  let h = VNImageRequestHandler(url: u)
  let r = VNGenerateForegroundInstanceMaskRequest()
  do {
    try h.perform([r])
    guard let o = r.results?.first else { print("none", a); continue }
    let pb = try o.generateScaledMaskForImage(forInstances: o.allInstances, from: h)
    let ci = CIImage(cvPixelBuffer: pb)
    let out = URL(fileURLWithPath: a.replacingOccurrences(of: "orig/", with: "mask/"))
    try ctx.writePNGRepresentation(of: ci, to: out, format: .L8, colorSpace: CGColorSpaceCreateDeviceGray())
    print("ok", a, o.allInstances.count)
  } catch { print("err", a, error) }
}
