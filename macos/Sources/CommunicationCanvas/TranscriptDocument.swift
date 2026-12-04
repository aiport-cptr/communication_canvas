import Foundation

struct TranscriptSpeaker: Codable, Hashable, Identifiable {
    let id: String
    var name: String
}

struct TranscriptSession: Codable {
    let id: String
    let schema: String
    let createdAt: String
    let source: [String: String]
    let model: String
    let language: String
    let sampleRate: Int
    let status: String
    let text: String
    let duration: Double
    let segments: [TranscriptSegment]
    var speakers: [TranscriptSpeaker]?
    let warnings: [String]?
}

struct TranscriptSegment: Codable {
    let text: String
    let start: Double
    let end: Double
    let words: [TranscriptWord]
    let status: String
    let speakerId: String?
}

struct TranscriptWord: Codable {
    let text: String
    let start: Double
    let end: Double
    let speakerId: String?
}

enum TranscriptExport {
    static func plainText(_ session: TranscriptSession, timestamps: Bool = false) -> String {
        if !timestamps && (session.speakers?.isEmpty ?? true) {
            return session.text.trimmingCharacters(in: .whitespacesAndNewlines) + "\n"
        }
        let lines = session.segments.map { segment in
            let text = textWithSpeaker(session, segment)
            return timestamps
                ? "[\(clockTime(segment.start)) → \(clockTime(segment.end))] \(text)"
                : text
        }
        return lines.joined(separator: "\n") + (lines.isEmpty ? "" : "\n")
    }

    static func srt(_ session: TranscriptSession) -> String {
        let blocks = session.segments.enumerated().compactMap { index, segment -> String? in
            guard !segment.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return nil }
            return "\(index + 1)\n\(srtTime(segment.start)) --> \(srtTime(segment.end))\n\(textWithSpeaker(session, segment))"
        }
        return blocks.joined(separator: "\n\n") + (blocks.isEmpty ? "" : "\n")
    }

    private static func textWithSpeaker(_ session: TranscriptSession, _ segment: TranscriptSegment) -> String {
        guard let speakerId = segment.speakerId else { return segment.text }
        let name = session.speakers?.first(where: { $0.id == speakerId })?.name ?? speakerId
        return "\(name): \(segment.text)"
    }

    private static func clockTime(_ seconds: Double) -> String {
        let value = max(0, Int(seconds.rounded()))
        return String(format: "%02d:%02d:%02d", value / 3600, (value % 3600) / 60, value % 60)
    }

    private static func srtTime(_ seconds: Double) -> String {
        let value = max(0, Int((seconds * 1000).rounded()))
        return String(
            format: "%02d:%02d:%02d,%03d",
            value / 3_600_000,
            (value % 3_600_000) / 60_000,
            (value % 60_000) / 1000,
            value % 1000
        )
    }
}
