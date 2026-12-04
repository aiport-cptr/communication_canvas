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

    enum CanvasExportFormat {
        case json, markdown
    }

    enum WorkspaceTab: String, CaseIterable, Identifiable {
        case transcript
        case canvas

        var id: String { rawValue }
        var title: String { self == .transcript ? "Расшифровка" : "Полотно" }
    }

    @Published var transcript = ""
    @Published var status = "Запускаю локальный движок…"
    @Published var isBusy = true
    @Published private(set) var busyStartedAt: Date? = Date()
    @Published var isRecording = false
    @Published var modelReady = false
    @Published var selectedSource: CaptureSource = .microphone
    @Published var futureContext = 320
    @Published var elapsed: Double = 0
    @Published var inputPeak: Double = 0
    @Published var inputDB: Double = -100
    @Published var currentSession: TranscriptSession?
    @Published var history: [TranscriptSession] = []
    @Published var diarizeFiles = false
    @Published var processingProgress: Double?
    @Published var canvasMarkdown = ""
    @Published var workspaceTab: WorkspaceTab = .transcript

    private let backend = LocalBackend()
    private let library = TranscriptLibrary()
    private let chunker = PCMChunker()
    private var capture: AudioCapturing?
    private var sessionData: Data?
    private var canvasData: Data?
    private var didStart = false

    var hasCanvas: Bool { canvasData != nil }

    init() {
        history = library.load()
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

    func buildCanvas() {
        guard let session = currentSession, !isBusy, !isRecording else { return }
        do {
            // Always send the selected document: the backend may have restarted or
            // may still hold a different session from an earlier transcription.
            let data: Data
            if let sessionData {
                data = sessionData
            } else {
                data = try TranscriptLibrary.encoder().encode(session)
            }
            guard let payload = try JSONSerialization.jsonObject(with: data) as? [String: Any] else {
                throw BackendError.invalidMessage
            }
            beginBusy()
            status = "Строю полотно обсуждения…"
            backend.send(["command": "build_canvas", "backend": "auto", "session": payload])
        } catch {
            fail("Не удалось подготовить расшифровку для полотна: \(error.localizedDescription)")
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
        inputPeak = 0
        inputDB = -100
        currentSession = nil
        sessionData = nil
        clearCanvas()
        beginBusy()
        status = "Расшифровываю \(url.lastPathComponent)…"
        backend.send([
            "command": "transcribe_file",
            "path": url.path,
            "diarize": diarizeFiles
        ])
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
                    data = try TranscriptLibrary.encoder().encode(session)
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

    func exportCanvas(_ format: CanvasExportFormat) {
        guard let canvasData else { return }
        let panel = NSSavePanel()
        panel.canCreateDirectories = true
        let extensionName = format == .json ? "json" : "md"
        panel.nameFieldStringValue = "Полотно обсуждения.\(extensionName)"
        guard panel.runModal() == .OK, let url = panel.url else { return }
        do {
            switch format {
            case .json:
                try canvasData.write(to: url, options: .atomic)
            case .markdown:
                try canvasMarkdown.write(to: url, atomically: true, encoding: .utf8)
            }
            status = "Полотно сохранено: \(url.lastPathComponent)"
        } catch {
            fail("Не удалось сохранить полотно: \(error.localizedDescription)")
        }
    }

    func selectSession(_ session: TranscriptSession) {
        guard !isBusy, !isRecording else { return }
        currentSession = session
        transcript = session.text
        elapsed = session.duration
        sessionData = try? TranscriptLibrary.encoder().encode(session)
        clearCanvas()
        status = "Открыта сохранённая расшифровка · \(sourceName(session))"
    }

    func deleteSession(_ session: TranscriptSession) {
        guard !isBusy, !isRecording else { return }
        do {
            try library.delete(session)
            history = library.load()
            if currentSession?.id == session.id {
                currentSession = nil
                sessionData = nil
                transcript = ""
                elapsed = 0
                clearCanvas()
                status = "Расшифровка удалена из локальной истории"
            }
        } catch {
            fail("Не удалось удалить расшифровку: \(error.localizedDescription)")
        }
    }

    func renameSpeaker(_ speakerId: String, to name: String) {
        guard var session = currentSession,
              let index = session.speakers?.firstIndex(where: { $0.id == speakerId }) else { return }
        let cleaned = name.trimmingCharacters(in: .whitespacesAndNewlines)
        session.speakers?[index].name = cleaned.isEmpty ? speakerId : cleaned
        do {
            let data = try library.save(session)
            currentSession = session
            sessionData = data
            history = library.load()
            status = "Имя спикера сохранено"
        } catch {
            fail("Не удалось сохранить имя спикера: \(error.localizedDescription)")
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
        inputPeak = 0
        inputDB = -100
        currentSession = nil
        sessionData = nil
        clearCanvas()
        beginBusy()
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
        beginBusy()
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
        case "progress":
            if let value = event["value"] as? Double {
                processingProgress = min(1, max(0, value))
            }
        case "warning":
            if let message = event["message"] as? String { status = message }
        case "model_ready":
            modelReady = true
            finishBusy()
            status = "Готово к локальной расшифровке"
        case "stream_started":
            finishBusy()
            isRecording = true
            status = selectedSource == .microphone ? "Слушаю микрофон…" : "Слушаю системный звук…"
        case "audio_progress":
            if let seconds = event["received_seconds"] as? Double { elapsed = seconds }
            if let peak = event["input_peak"] as? Double { inputPeak = peak }
            if let decibels = event["input_db"] as? Double { inputDB = decibels }
        case "partial":
            if let fullText = event["full_text"] as? String { transcript = fullText }
            if let seconds = event["received_seconds"] as? Double { elapsed = seconds }
        case "session":
            receiveSession(event["session"])
        case "canvas":
            receiveCanvas(event["canvas"], markdown: event["markdown"] as? String)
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
            transcript = session.text
            elapsed = session.duration
            isRecording = false
            var persistenceWarning = ""
            do {
                sessionData = try library.save(session, originalData: data)
                history = library.load()
            } catch {
                sessionData = data
                persistenceWarning = " · не сохранено в истории"
            }
            finishBusy()
            let warning = session.warnings?.isEmpty == false ? " · есть предупреждение" : ""
            status = "Готово · \(formattedDuration(session.duration)) · \(session.model)\(warning)\(persistenceWarning)"
        } catch {
            fail("Не удалось разобрать результат: \(error.localizedDescription)")
        }
    }

    private func receiveCanvas(_ value: Any?, markdown: String?) {
        guard let value,
              let data = try? JSONSerialization.data(withJSONObject: value, options: [.prettyPrinted, .sortedKeys]) else {
            fail("Не удалось прочитать полотно обсуждения")
            return
        }
        canvasData = data
        canvasMarkdown = markdown ?? String(decoding: data, as: UTF8.self)
        finishBusy()
        isRecording = false
        workspaceTab = .canvas
        status = "Полотно построено · выводы связаны с исходными сегментами"
    }

    private func beginBusy() {
        if busyStartedAt == nil {
            busyStartedAt = Date()
        }
        processingProgress = nil
        isBusy = true
    }

    private func finishBusy() {
        isBusy = false
        busyStartedAt = nil
        processingProgress = nil
    }

    private func clearCanvas() {
        canvasData = nil
        canvasMarkdown = ""
        workspaceTab = .transcript
    }

    private func fail(_ message: String) {
        if let activeCapture = capture {
            capture = nil
            Task { await activeCapture.stop() }
        }
        status = message
        finishBusy()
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

    private func sourceName(_ session: TranscriptSession) -> String {
        session.source["name"] ?? (session.source["kind"] == "microphone" ? "Микрофон" : "Запись звука")
    }

    private func formattedDuration(_ duration: Double) -> String {
        let seconds = max(0, Int(duration.rounded()))
        return String(format: "%02d:%02d", seconds / 60, seconds % 60)
    }
}
