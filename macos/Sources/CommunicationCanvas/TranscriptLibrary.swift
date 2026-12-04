import Foundation

struct TranscriptLibrary {
    static func encoder() -> JSONEncoder {
        let encoder = JSONEncoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        return encoder
    }

    private var directory: URL {
        let root = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        return root.appendingPathComponent("CommunicationCanvas/Transcripts", isDirectory: true)
    }

    func load() -> [TranscriptSession] {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        guard let files = try? FileManager.default.contentsOfDirectory(
            at: directory, includingPropertiesForKeys: nil
        ) else { return [] }
        return files.filter { $0.pathExtension == "json" }.compactMap { url in
            guard let data = try? Data(contentsOf: url) else { return nil }
            return try? decoder.decode(TranscriptSession.self, from: data)
        }.sorted { $0.createdAt > $1.createdAt }
    }

    @discardableResult
    func save(_ session: TranscriptSession, originalData: Data? = nil) throws -> Data {
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        let data: Data
        if let originalData {
            data = originalData
        } else {
            data = try Self.encoder().encode(session)
        }
        try data.write(to: directory.appendingPathComponent("\(session.id).json"), options: .atomic)
        return data
    }

    func delete(_ session: TranscriptSession) throws {
        try FileManager.default.removeItem(at: directory.appendingPathComponent("\(session.id).json"))
    }
}
