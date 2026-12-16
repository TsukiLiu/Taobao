import CoreVideo
import Foundation
import ImageIO
import Vision

struct Bounds: Encodable {
    let size: [Int]
    let box: [Int]
}

@available(macOS 14.0, *)
func subjectBounds(_ path: String) throws -> Bounds? {
    let url = URL(fileURLWithPath: path)
    let source = CGImageSourceCreateWithURL(url as CFURL, nil)
    let properties = source.flatMap { CGImageSourceCopyPropertiesAtIndex($0, 0, nil) }
        as? [String: Any]
    let value = (properties?[kCGImagePropertyOrientation as String] as? NSNumber)?.uint32Value ?? 1
    let orientation = CGImagePropertyOrientation(rawValue: value) ?? .up
    let request = VNGenerateForegroundInstanceMaskRequest()
    let handler = VNImageRequestHandler(url: url, orientation: orientation, options: [:])
    try handler.perform([request])
    guard let observation = request.results?.first, !observation.allInstances.isEmpty else {
        return nil
    }
    let mask = try observation.generateScaledMaskForImage(
        forInstances: observation.allInstances, from: handler
    )
    guard CVPixelBufferLockBaseAddress(mask, .readOnly) == kCVReturnSuccess else { return nil }
    defer { CVPixelBufferUnlockBaseAddress(mask, .readOnly) }
    guard let base = CVPixelBufferGetBaseAddress(mask) else { return nil }

    let width = CVPixelBufferGetWidth(mask)
    let height = CVPixelBufferGetHeight(mask)
    let stride = CVPixelBufferGetBytesPerRow(mask)
    var left = width, top = height, right = 0, bottom = 0

    func include(_ x: Int, _ y: Int) {
        left = min(left, x)
        top = min(top, y)
        right = max(right, x + 1)
        bottom = max(bottom, y + 1)
    }

    switch CVPixelBufferGetPixelFormatType(mask) {
    case kCVPixelFormatType_OneComponent32Float:
        for y in 0..<height {
            let row = base.advanced(by: y * stride).assumingMemoryBound(to: Float.self)
            for x in 0..<width where row[x] >= 0.5 { include(x, y) }
        }
    case kCVPixelFormatType_OneComponent8:
        for y in 0..<height {
            let row = base.advanced(by: y * stride).assumingMemoryBound(to: UInt8.self)
            for x in 0..<width where row[x] >= 128 { include(x, y) }
        }
    default:
        return nil
    }

    guard left < right, top < bottom else { return nil }
    return Bounds(size: [width, height], box: [left, top, right, bottom])
}

let input = FileHandle.standardInput.readDataToEndOfFile()
let paths = try JSONDecoder().decode([String].self, from: input)
var batch: [String: Bounds] = [:]
if #available(macOS 14.0, *) {
    for path in paths {
        batch[path] = autoreleasepool { try? subjectBounds(path) }
    }
}
FileHandle.standardOutput.write(try JSONEncoder().encode(batch))
