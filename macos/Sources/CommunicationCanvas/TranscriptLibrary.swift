import Foundation

/// Stores transcript JSON documents locally; original audio is never copied.
final class TranscriptLibrary {
    private let manager = FileManager.default
    private let directory: URL

    init() {
        let root = manager.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        directory = root.appendingPathComponent("CommunicationCanvas/Transcripts", isDirectory: true)
    }

    func load() -> [TranscriptSession] {
        try? manager.createDirectory(at: directory, withIntermediateDirectories: true)
        let files = (try? manager.contentsOfDirectory(
            at: directory,
            includingPropertiesForKeys: nil,
            options: [.skipsHiddenFiles]
        )) ?? []
        let decoder = Self.decoder()
        return files.compactMap { url in
            guard url.pathExtension == "json",
                  let data = try? Data(contentsOf: url),
                  let session = try? decoder.decode(TranscriptSession.self, from: data) else {
                return nil
            }
            return session
        }.sorted(by: Self.newestFirst)
    }

    @discardableResult
    func save(_ session: TranscriptSession, originalData: Data? = nil) throws -> Data {
        try manager.createDirectory(at: directory, withIntermediateDirectories: true)
        let data: Data
        if let originalData {
            data = originalData
        } else {
            data = try Self.encoder().encode(session)
        }
        try data.write(to: file(for: session.id), options: .atomic)
        return data
    }

    func delete(_ session: TranscriptSession) throws {
        try manager.removeItem(at: file(for: session.id))
    }

    static func encoder() -> JSONEncoder {
        let encoder = JSONEncoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        return encoder
    }

    static func decoder() -> JSONDecoder {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return decoder
    }

    private func file(for id: String) -> URL {
        let safeID = id.replacingOccurrences(of: "/", with: "_")
        return directory.appendingPathComponent("\(safeID).json")
    }

    private static func newestFirst(_ left: TranscriptSession, _ right: TranscriptSession) -> Bool {
        if left.createdAt == right.createdAt {
            return left.id < right.id
        }
        return left.createdAt > right.createdAt
    }
}
