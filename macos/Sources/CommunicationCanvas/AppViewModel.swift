import AVFoundation
import AppKit
import Combine
import Foundation

@MainActor
final class AppViewModel: ObservableObject {
    enum CaptureSource: String, CaseIterable, Identifiable {
        case microphone
        case systemAudio

        var id: String { rawValue }
        var title: String {
            switch self {
            case .microphone: return "Микрофон"
            case .systemAudio: return "Системный звук"
            }
        }

        var documentKind: String {
            switch self {
            case .microphone: return "microphone"
            case .systemAudio: return "system_audio"
            }
        }
    }

    enum ExportFormat {
        case json, txt, srt
    }

    @Published var transcript = ""
    @Published var status = "Запускаю локальный движок…"
    @Published var isBusy = true
    @Published var isRecording = false
    @Published var modelReady = false
    @Published var selectedSource: CaptureSource = .microphone
    @Published var futureContext = 320
    @Published var elapsed: Double = 0
    @Published var currentSession: TranscriptSession?

    private let backend = LocalBackend()
    private let chunker = PCMChunker()
    private var capture: AudioCapturing?
    private var sessionData: Data?
    private var didStart = false

    init() {
        backend.onEvent = { [weak self] event in
            DispatchQueue.main.async {
                self?.handle(event)
            }
        }
    }

    func start() {
        guard !didStart else { return }
        didStart = true
        do {
            try backend.start()
        } catch {
            fail(error.localizedDescription)
        }
    }

    func toggleRecording() {
        Task {
            if isRecording {
                await stopRecording()
            } else {
                await startRecording()
            }
        }
    }

    func chooseAndTranscribeFile() {
        guard modelReady, !isBusy, !isRecording else { return }
        let panel = NSOpenPanel()
        panel.title = "Выберите аудио- или видеофайл"
        panel.allowsMultipleSelection = false
        panel.canChooseDirectories = false
        panel.allowedFileTypes = ["wav", "mp3", "m4a", "aac", "flac", "ogg", "mp4", "mov", "mkv", "webm"]
        guard panel.runModal() == .OK, let url = panel.url else { return }
        transcript = ""
        elapsed = 0
        currentSession = nil
        sessionData = nil
        isBusy = true
        status = "Расшифровываю \(url.lastPathComponent)…"
        backend.send(["command": "transcribe_file", "path": url.path])
    }

    func export(_ format: ExportFormat) {
        guard let session = currentSession else { return }
        let panel = NSSavePanel()
        panel.canCreateDirectories = true
        let extensionName: String
        switch format {
        case .json: extensionName = "json"
        case .txt: extensionName = "txt"
        case .srt: extensionName = "srt"
        }
        panel.nameFieldStringValue = "Расшифровка.\(extensionName)"
        guard panel.runModal() == .OK, let url = panel.url else { return }
        do {
            switch format {
            case .json:
                let data: Data
                if let sessionData {
                    data = sessionData
                } else {
                    data = try JSONEncoder().encode(session)
                }
                try data.write(to: url, options: .atomic)
            case .txt:
                try TranscriptExport.plainText(session).write(to: url, atomically: true, encoding: .utf8)
            case .srt:
                try TranscriptExport.srt(session).write(to: url, atomically: true, encoding: .utf8)
            }
            status = "Сохранено: \(url.lastPathComponent)"
        } catch {
            fail("Не удалось сохранить файл: \(error.localizedDescription)")
        }
    }

    func shutdown() {
        backend.stop()
    }

    private func startRecording() async {
        guard modelReady, !isBusy, !isRecording else { return }
        if selectedSource == .microphone, !(await requestMicrophoneAccess()) {
            fail(AudioCaptureError.microphoneDenied.localizedDescription)
            return
        }
        transcript = ""
        elapsed = 0
        currentSession = nil
        sessionData = nil
        isBusy = true
        status = "Запрашиваю доступ к звуку…"
        chunker.reset()

        let source: [String: String] = ["kind": selectedSource.documentKind]
        backend.send([
            "command": "start_stream",
            "source": source,
            "future_context_ms": futureContext
        ])

        let capture: AudioCapturing = selectedSource == .microphone
            ? MicrophoneCapture()
            : SystemAudioCapture()
        self.capture = capture
        let backend = self.backend
        let chunker = self.chunker
        do {
            try await capture.start(onAudio: { data in
                for packet in chunker.append(data) {
                    backend.send([
                        "command": "audio",
                        "audio_base64": packet.base64EncodedString()
                    ])
                }
            }, onError: { [weak self] message in
                DispatchQueue.main.async {
                    self?.fail("Захват звука остановлен: \(message)")
                }
            })
        } catch {
            backend.send(["command": "cancel_stream"])
            self.capture = nil
            fail(error.localizedDescription)
        }
    }

    private func stopRecording() async {
        guard let capture else { return }
        isBusy = true
        status = "Останавливаю захват…"
        await capture.stop()
        self.capture = nil
        isRecording = false
        if let remainder = chunker.flush() {
            backend.send([
                "command": "audio",
                "audio_base64": remainder.base64EncodedString()
            ])
        }
        backend.send(["command": "stop_stream"])
        status = "Завершаю распознавание…"
    }

    private func handle(_ event: [String: Any]) {
        guard let type = event["type"] as? String else { return }
        switch type {
        case "ready":
            status = "Загружаю GigaAM. При первом запуске потребуется скачать модель…"
            backend.send(["command": "load_model"])
        case "status":
            if let message = event["message"] as? String { status = message }
        case "model_ready":
            modelReady = true
            isBusy = false
            status = "Готово к локальной расшифровке"
        case "stream_started":
            isBusy = false
            isRecording = true
            status = selectedSource == .microphone ? "Слушаю микрофон…" : "Слушаю системный звук…"
        case "partial":
            if let fullText = event["full_text"] as? String { transcript = fullText }
            if let seconds = event["received_seconds"] as? Double { elapsed = seconds }
        case "session":
            receiveSession(event["session"])
        case "error":
            fail((event["message"] as? String) ?? "Неизвестная ошибка локального движка")
        case "stream_cancelled", "pong", "bye":
            break
        default:
            break
        }
    }

    private func receiveSession(_ value: Any?) {
        guard let value,
              let data = try? JSONSerialization.data(withJSONObject: value, options: [.prettyPrinted, .sortedKeys]) else {
            fail("Не удалось прочитать результат расшифровки")
            return
        }
        do {
            let decoder = JSONDecoder()
            decoder.keyDecodingStrategy = .convertFromSnakeCase
            let session = try decoder.decode(TranscriptSession.self, from: data)
            currentSession = session
            sessionData = data
            transcript = session.text
            elapsed = session.duration
            isRecording = false
            isBusy = false
            status = "Готово · \(formattedDuration(session.duration)) · \(session.model)"
        } catch {
            fail("Не удалось разобрать результат: \(error.localizedDescription)")
        }
    }

    private func fail(_ message: String) {
        if let activeCapture = capture {
            capture = nil
            Task { await activeCapture.stop() }
        }
        status = message
        isBusy = false
        isRecording = false
        if !backend.isRunning {
            modelReady = false
        }
    }

    private func requestMicrophoneAccess() async -> Bool {
        switch AVCaptureDevice.authorizationStatus(for: .audio) {
        case .authorized: return true
        case .denied, .restricted: return false
        case .notDetermined:
            return await withCheckedContinuation { continuation in
                AVCaptureDevice.requestAccess(for: .audio) { granted in
                    continuation.resume(returning: granted)
                }
            }
        @unknown default: return false
        }
    }

    private func formattedDuration(_ duration: Double) -> String {
        let seconds = max(0, Int(duration.rounded()))
        return String(format: "%02d:%02d", seconds / 60, seconds % 60)
    }
}
