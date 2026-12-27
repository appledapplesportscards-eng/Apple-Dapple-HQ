import Foundation
import AppKit
import PDFKit
guard CommandLine.arguments.count == 3,
let doc = PDFDocument(url: URL(fileURLWithPath: CommandLine.arguments[1])),
let page = doc.page(at: 0), doc.pageCount == 1 else { exit(2) }
let rect = page.bounds(for: .mediaBox)
let image = page.thumbnail(of: NSSize(width: 612, height: 792), for: .mediaBox)
guard let tiff = image.tiffRepresentation,
let bitmap = NSBitmapImageRep(data: tiff),
let png = bitmap.representation(using: .png, properties: [:]) else { exit(3) }
try png.write(to: URL(fileURLWithPath: CommandLine.arguments[2]))
let result: [String: Any] = ["pages":doc.pageCount,"width":rect.width,"height":rect.height]
print(String(data:try JSONSerialization.data(withJSONObject:result),encoding:.utf8)!)
