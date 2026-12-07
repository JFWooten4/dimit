import Foundation
import CryptoKit

func examples(_ data: Data, _ config: URLSessionConfiguration) {
    // ruleid: swift-weak-digest
    _ = Insecure.MD5.hash(data: data)
    // ok: swift-weak-digest
    _ = SHA256.hash(data: data)
    // ruleid: swift-plaintext-url
    _ = URL(string: "http://example.invalid")
    // ok: swift-plaintext-url
    _ = URL(string: "https://example.invalid")
    // ruleid: swift-legacy-tls
    config.tlsMinimumSupportedProtocolVersion = .TLSv10
    // ok: swift-legacy-tls
    config.tlsMinimumSupportedProtocolVersion = .TLSv12
}
