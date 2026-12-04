import Foundation

struct TranscriptSpeaker: Codable, Hashable, Identifiable {
    var id: String
    var name: String
}

struct TranscriptWord: Codable, Hashable {
    var text: String
    var start: Double
    var end: Double
    var speakerId: String?
}

struct TranscriptSegment: Codable, Hashable, Identifiable {
    var id: String { "\(start)-\(end)-\(text)" }
    var text: String
    var start: Double
    var end: Double
    var words: [TranscriptWord]
    var status: String
    var speakerId: String?
}

struct TranscriptSession: Codable, Hashable, Identifiable {
    var id: String
    var schema: String
    var source: [String: String]
    var model: String
    var language: String
    var createdAt: String
    var sampleRate: Int
    var status: String
    var text: String
    var duration: Double
    var segments: [TranscriptSegment]
    var speakers: [TranscriptSpeaker]?
    var warnings: [String]?
    var metadata: [String: MetadataValue]

    var displayName: String {
        source["name"] ?? (source["kind"] == "microphone" ? "Запись микрофона" : "Расшифровка")
    }

    var speakerNames: [String: String] {
        Dictionary(uniqueKeysWithValues: (speakers ?? []).map { ($0.id, $0.name) })
    }

    func speakerName(for segment: TranscriptSegment) -> String? {
        guard let id = segment.speakerId else { return nil }
        return speakerNames[id] ?? id
    }

    func plainText(timestamps: Bool = false) -> String {
        if !timestamps && (speakers ?? []).isEmpty { return text }
        return segments.map { segment in
            var value = segment.text
            if let speaker = speakerName(for: segment) { value = "\(speaker): \(value)" }
            if timestamps { value = "[\(Clock.short(segment.start)) → \(Clock.short(segment.end))] \(value)" }
            return value
        }.joined(separator: "\n")
    }

    func srt() -> String {
        segments.enumerated().map { index, segment in
            var text = segment.text
            if let speaker = speakerName(for: segment) { text = "\(speaker): \(text)" }
            return "\(index + 1)\n\(Clock.srt(segment.start)) --> \(Clock.srt(segment.end))\n\(text)"
        }.joined(separator: "\n\n") + "\n"
    }
}

enum MetadataValue: Codable, Hashable {
    case string(String)
    case number(Double)
    case bool(Bool)
    case object([String: MetadataValue])
    case array([MetadataValue])
    case null

    init(from decoder: Decoder) throws {
        let container = try decoder.singleValueContainer()
        if container.decodeNil() { self = .null }
        else if let value = try? container.decode(Bool.self) { self = .bool(value) }
        else if let value = try? container.decode(Double.self) { self = .number(value) }
        else if let value = try? container.decode(String.self) { self = .string(value) }
        else if let value = try? container.decode([String: MetadataValue].self) { self = .object(value) }
        else { self = .array(try container.decode([MetadataValue].self)) }
    }

    func encode(to encoder: Encoder) throws {
        var container = encoder.singleValueContainer()
        switch self {
        case .string(let value): try container.encode(value)
        case .number(let value): try container.encode(value)
        case .bool(let value): try container.encode(value)
        case .object(let value): try container.encode(value)
        case .array(let value): try container.encode(value)
        case .null: try container.encodeNil()
        }
    }
}

struct DiscussionCanvas: Codable {
    var id: String
    var schema: String
    var transcriptId: String
    var createdAt: String
    var summary: String
    var analyzer: [String: MetadataValue]
    var segments: [CanvasSegment]
    var speakers: [TranscriptSpeaker]?
    var topics: [CanvasTopic]
    var items: [CanvasItem]
    var transitions: [CanvasTransition]
    var interpretations: [AgentInterpretation]
    var awarenessBoard: AwarenessBoard
    var warnings: [String]
}

struct CanvasSegment: Codable, Identifiable {
    var id: String
    var index: Int
    var start: Double
    var end: Double
    var text: String
    var speakerId: String?
    var speakerName: String?
}

struct CanvasTopic: Codable, Identifiable {
    var id: String
    var title: String
    var summary: String
    var status: String
    var parentId: String?
    var start: Double
    var end: Double
    var segmentIds: [String]
    var keywords: [String]
}

struct Evidence: Codable, Hashable {
    var segmentId: String
    var start: Double
    var end: Double
    var text: String
    var speakerId: String?
    var speakerName: String?
}

struct CanvasItem: Codable, Identifiable {
    var id: String
    var kind: String
    var text: String
    var status: String
    var topicId: String?
    var confidence: Double
    var evidence: [Evidence]
    var resolutionSegmentId: String?
}

struct CanvasTransition: Codable, Identifiable {
    var id: String
    var kind: String
    var fromTopicId: String
    var toTopicId: String
    var segmentId: String
    var confidence: Double
}

struct AgentInterpretation: Codable, Identifiable {
    var id: String { agentId }
    var agentId: String
    var lens: String
    var summary: String
    var observations: [AgentObservation]
}

struct AgentObservation: Codable {
    var statement: String
    var evidenceSegmentIds: [String]
    var confidence: Double
}

struct AwarenessBoard: Codable {
    var scope: String
    var limitations: [String]
    var hypotheses: [AwarenessHypothesis]
}

struct AwarenessHypothesis: Codable, Identifiable {
    var id: String
    var kind: String
    var statement: String
    var evidenceSegmentIds: [String]
    var confidence: String
    var alternativeExplanations: [String]
}

enum Clock {
    static func short(_ seconds: Double) -> String {
        let value = max(0, Int(seconds))
        return String(format: "%02d:%02d", value / 60, value % 60)
    }

    static func srt(_ seconds: Double) -> String {
        var milliseconds = max(0, Int((seconds * 1000).rounded()))
        let hours = milliseconds / 3_600_000
        milliseconds %= 3_600_000
        let minutes = milliseconds / 60_000
        milliseconds %= 60_000
        let secs = milliseconds / 1000
        milliseconds %= 1000
        return String(format: "%02d:%02d:%02d,%03d", hours, minutes, secs, milliseconds)
    }
}
