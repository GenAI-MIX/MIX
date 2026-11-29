// macOS Vision 글자 인식 (PaddleOCR을 설치할 수 없는 환경용).
// 사용: vision_ocr <이미지 경로>  →  한 줄에 하나씩 JSON {"text", "conf", "quad": [[x,y]x4]} (왼쪽 위 원점 픽셀 좌표)
import Foundation
import Vision
import AppKit

let path = CommandLine.arguments[1]
guard let img = NSImage(contentsOfFile: path),
      let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
    FileHandle.standardError.write("cannot open \(path)\n".data(using: .utf8)!)
    exit(1)
}
let W = Double(cg.width), H = Double(cg.height)
let req = VNRecognizeTextRequest()
req.recognitionLevel = .accurate
req.recognitionLanguages = ["ko-KR", "en-US"]
req.usesLanguageCorrection = false
req.minimumTextHeight = 0.004
try VNImageRequestHandler(cgImage: cg, options: [:]).perform([req])
for obs in req.results ?? [] {
    guard let cand = obs.topCandidates(1).first else { continue }
    func p(_ q: CGPoint) -> [Double] { [q.x * W, (1 - q.y) * H] }
    let quad = [p(obs.topLeft), p(obs.topRight), p(obs.bottomRight), p(obs.bottomLeft)]
    let o: [String: Any] = ["text": cand.string, "conf": Double(cand.confidence), "quad": quad]
    let d = try JSONSerialization.data(withJSONObject: o)
    print(String(data: d, encoding: .utf8)!)
}
