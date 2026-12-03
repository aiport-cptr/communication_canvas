import AVFoundation
import CoreMedia
import Foundation
import ScreenCaptureKit

protocol AudioCapturing: AnyObject {
    func start(
        onAudio: @escaping (Data) -> Void,
        onError: @escaping (String) -> Void
    ) async throws
    func stop() async
}

enum AudioCaptureError: LocalizedError {
    case noDisplay
    case invalidAudio
    case microphoneDenied

    var errorDescription: String? {
        switch self {
        case .noDisplay: return "Не найден дисплей для захвата системного звука."
        case .invalidAudio: return "Не удалось преобразовать аудиопоток в PCM."
        case .microphoneDenied: return "Доступ к микрофону запрещён. Разрешите его в Настройках macOS."
        }
    }
}

/// Converts captured buffers to mono float32 PCM at GigaAM's required 16 kHz.
final class PCMConverter {
    let inputFormat: AVAudioFormat
    private let outputFormat: AVAudioFormat
    private let converter: AVAudioConverter

    init?(inputFormat: AVAudioFormat) {
        guard inputFormat.sampleRate > 0,
              let outputFormat = AVAudioFormat(
                commonFormat: .pcmFormatFloat32,
                sampleRate: 16_000,
                channels: 1,
                interleaved: false
              ),
              let converter = AVAudioConverter(from: inputFormat, to: outputFormat) else {
            return nil
        }
        self.inputFormat = inputFormat
        self.outputFormat = outputFormat
        self.converter = converter
    }

    func convert(_ input: AVAudioPCMBuffer) -> Data? {
        let ratio = outputFormat.sampleRate / inputFormat.sampleRate
        let capacity = AVAudioFrameCount(ceil(Double(input.frameLength) * ratio) + 128)
        guard capacity > 0,
              let output = AVAudioPCMBuffer(pcmFormat: outputFormat, frameCapacity: capacity) else {
            return nil
        }
        var suppliedInput = false
        var conversionError: NSError?
        let status = converter.convert(to: output, error: &conversionError) { _, outStatus in
            if suppliedInput {
                outStatus.pointee = .endOfStream
                return nil
            }
            suppliedInput = true
            outStatus.pointee = .haveData
            return input
        }
        guard status != .error, output.frameLength > 0,
              let samples = output.floatChannelData?[0] else {
            return nil
        }
        return Data(bytes: samples, count: Int(output.frameLength) * MemoryLayout<Float>.size)
    }
}

final class MicrophoneCapture: NSObject, AudioCapturing {
    private let engine = AVAudioEngine()
    private var converter: PCMConverter?

    func start(
        onAudio: @escaping (Data) -> Void,
        onError: @escaping (String) -> Void
    ) async throws {
        let input = engine.inputNode
        let format = input.outputFormat(forBus: 0)
        guard let converter = PCMConverter(inputFormat: format) else {
            throw AudioCaptureError.invalidAudio
        }
        self.converter = converter
        input.installTap(onBus: 0, bufferSize: 2048, format: format) { buffer, _ in
            if let data = converter.convert(buffer) {
                onAudio(data)
            }
        }
        engine.prepare()
        do {
            try engine.start()
        } catch {
            input.removeTap(onBus: 0)
            throw error
        }
    }

    func stop() async {
        engine.inputNode.removeTap(onBus: 0)
        engine.stop()
        converter = nil
    }
}

final class SystemAudioCapture: NSObject, AudioCapturing, SCStreamOutput, SCStreamDelegate {
    private var stream: SCStream?
    private var converter: PCMConverter?
    private var onAudio: ((Data) -> Void)?
    private var onError: ((String) -> Void)?
    private let outputQueue = DispatchQueue(label: "communication-canvas.system-audio")

    func start(
        onAudio: @escaping (Data) -> Void,
        onError: @escaping (String) -> Void
    ) async throws {
        self.onAudio = onAudio
        self.onError = onError
        let content = try await SCShareableContent.excludingDesktopWindows(
            false,
            onScreenWindowsOnly: true
        )
        guard let display = content.displays.first else { throw AudioCaptureError.noDisplay }
        let currentApplications = content.applications.filter {
            $0.bundleIdentifier == Bundle.main.bundleIdentifier
        }
        let filter = SCContentFilter(
            display: display,
            excludingApplications: currentApplications,
            exceptingWindows: []
        )
        let configuration = SCStreamConfiguration()
        configuration.width = 2
        configuration.height = 2
        configuration.minimumFrameInterval = CMTime(value: 1, timescale: 1)
        configuration.capturesAudio = true
        configuration.excludesCurrentProcessAudio = true
        configuration.sampleRate = 16_000
        configuration.channelCount = 1
        configuration.queueDepth = 5

        let stream = SCStream(filter: filter, configuration: configuration, delegate: self)
        self.stream = stream
        try stream.addStreamOutput(self, type: .audio, sampleHandlerQueue: outputQueue)
        try await stream.startCapture()
    }

    func stop() async {
        if let stream {
            try? await stream.stopCapture()
        }
        stream = nil
        converter = nil
        onAudio = nil
        onError = nil
    }

    func stream(
        _ stream: SCStream,
        didOutputSampleBuffer sampleBuffer: CMSampleBuffer,
        of outputType: SCStreamOutputType
    ) {
        guard outputType == .audio, sampleBuffer.isValid,
              let input = Self.pcmBuffer(from: sampleBuffer) else { return }
        if converter == nil || converter?.inputFormat.sampleRate != input.format.sampleRate ||
            converter?.inputFormat.channelCount != input.format.channelCount {
            converter = PCMConverter(inputFormat: input.format)
        }
        if let data = converter?.convert(input) {
            onAudio?(data)
        }
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) {
        onError?(error.localizedDescription)
    }

    private static func pcmBuffer(from sampleBuffer: CMSampleBuffer) -> AVAudioPCMBuffer? {
        guard let description = CMSampleBufferGetFormatDescription(sampleBuffer),
              let format = AVAudioFormat(cmAudioFormatDescription: description) else { return nil }
        let frames = CMSampleBufferGetNumSamples(sampleBuffer)
        guard frames > 0,
              let buffer = AVAudioPCMBuffer(
                pcmFormat: format,
                frameCapacity: AVAudioFrameCount(frames)
              ) else { return nil }
        buffer.frameLength = AVAudioFrameCount(frames)
        let status = CMSampleBufferCopyPCMDataIntoAudioBufferList(
            sampleBuffer,
            at: 0,
            frameCount: Int32(frames),
            into: buffer.mutableAudioBufferList
        )
        return status == noErr ? buffer : nil
    }
}
