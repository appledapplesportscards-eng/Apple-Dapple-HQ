import Foundation
import Vision
import ImageIO
guard CommandLine.arguments.count == 2 else { exit(2) }
let url=URL(fileURLWithPath:CommandLine.arguments[1])
let request=VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.usesLanguageCorrection = false
do {
 try VNImageRequestHandler(url:url,options:[:]).perform([request])
 let items=(request.results ?? []).compactMap { $0.topCandidates(1).first }
 let data=try JSONSerialization.data(withJSONObject: items.map { ["text":$0.string, "confidence":$0.confidence] })
 FileHandle.standardOutput.write(data)
} catch { fputs("OCR failed\n",stderr);exit(1) }
