import Combine
import Foundation
import SwiftUI
import UniformTypeIdentifiers

@MainActor
final class AppViewModel: ObservableObject {
    @Published var status = "Запускаю локальный движок…"
    @Published var isModelReady = false
    @Published var isBusy = false
    @Published var isRecording = false
    @Published var captureMode: CaptureMode = .microphone
    @Published var partialText = ""
    @Published var currentSession: TranscriptSession?
    @Published var currentCanvas: DiscussionCanvas?
    @Published var canvasMarkdown = ""
    @Published var selectedTab = 0
    @Published var errorMessage: String?
    @Published var showError = false
    @Published var engineVersion = ""
    @Published var recordingStartedAt: Date?
    @Published var receivedSeconds: Double = 0
    @Published var inputPeak: Double = 0
    @Published var inputDB: Double = -100
    @Published var history: [TranscriptSession] = []
    @Published var diarizeFiles = false
    @Published var processingProgress: Double?
    private let backend = BackendProcess()
    private let microphone = MicrophoneCapture()
    private let systemAudio = SystemAudioCapture()
    private let library = TranscriptLibrary()
    private var sessionData: Data?

    enum CaptureMode: String, CaseIterable, Identifiable {
        case microphone = "Микрофон"
        case system = "Системный звук"
        var id: String { rawValue }
    }

    init() {
        history = library.load()
        backend.onEvent = { [weak self] event in self?.handle(event) }
        backend.onFailure = { [weak self] message in
            self?.isBusy = false
            self?.isRecording = false
            self?.microphone.stop()
            self?.systemAudio.stop()
            self?.fail(message)
        }
        Task {
            do {
                try backend.start()
                try await Task.sleep(for: .milliseconds(200))
                backend.send(["command": "ping", "id": UUID().uuidString])
            } catch {
                fail("Не удалось запустить Python-движок. Выполните macos/Scripts/setup.sh. \(error.localizedDescription)")
            }
        }
    }

    func loadModel() {
        guard !isBusy else { return }
        beginBusy()
        status = "Загружаю GigaAM. При первом запуске скачивается модель…"
        backend.send(["command": "load_model"])
    }

    func chooseFile() {
        guard !isBusy, !isRecording else { return }
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = false
        panel.canChooseDirectories = false
        panel.message = "Выберите аудио- или видеофайл с речью"
        if panel.runModal() == .OK, let url = panel.url { transcribe(url) }
    }

    func transcribe(_ url: URL) {
        beginBusy()
        currentCanvas = nil
        canvasMarkdown = ""
        status = diarizeFiles
            ? "Расшифровываю файл, затем разделю голоса. Длинные записи требуют времени…"
            : "Расшифровываю файл. Длинные записи требуют времени…"
        partialText = ""
        backend.send([
            "command": "transcribe_file",
            "path": url.path,
            "diarize": diarizeFiles
        ])
    }

    func toggleRecording() {
        if isRecording {
            stopRecording()
        } else {
            startRecording()
        }
    }

    func startRecording() {
        guard isModelReady, !isBusy else {
            if !isModelReady { loadModel() }
            return
        }
        errorMessage = nil
        partialText = ""
        currentSession = nil
        sessionData = nil
        currentCanvas = nil
        receivedSeconds = 0
        inputPeak = 0
        inputDB = -100
        recordingStartedAt = Date()
        isRecording = true
        status = captureMode == .microphone
            ? "Идёт запись микрофона. Говорите; паузы помогают сегментации…"
            : "Выберите окно или экран. Звук записи будет отправлен в GigaAM…"
        let source: [String: Any] = captureMode == .microphone
            ? ["kind": "microphone", "name": "Микрофон"]
            : ["kind": "system-audio", "name": "Системный звук"]
        backend.send(["command": "start_stream", "source": source])
    }

    func stopRecording() {
        guard isRecording else { return }
        isRecording = false
        isBusy = true
        status = "Завершаю распознавание последних фрагментов…"
        backend.send(["command": "stop_stream"])
    }

    func cancelRecording() {
        guard isRecording else { return }
        microphone.stop()
        systemAudio.stop()
        isRecording = false
        isBusy = false
        recordingStartedAt = nil
        status = "Запись отменена"
        backend.send(["command": "cancel_stream"])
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
            backend.send([
                "command": "build_canvas",
                "backend": "auto",
                "session": payload
            ])
        } catch {
            fail("Не удалось подготовить расшифровку для полотна: \(error.localizedDescription)")
        }
    }

    func selectSession(_ session: TranscriptSession) {
        guard !isBusy, !isRecording else { return }
        currentSession = session
        sessionData = nil
        currentCanvas = nil
        canvasMarkdown = ""
        partialText = session.text
        status = "Открыта сохранённая расшифровка; повторное распознавание не нужно"
        selectedTab = 0
    }

    func deleteSession(_ session: TranscriptSession) {
        do {
            try library.delete(session)
            history = library.load()
            if currentSession?.id == session.id {
                currentSession = nil
                sessionData = nil
                currentCanvas = nil
                partialText = ""
            }
        } catch {
            fail("Не удалось удалить расшифровку: \(error.localizedDescription)")
        }
    }

    func renameSpeaker(_ speaker: TranscriptSpeaker, name: String) {
        guard var session = currentSession else { return }
        let trimmed = name.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        if var speakers = session.speakers,
           let index = speakers.firstIndex(where: { $0.id == speaker.id }) {
            speakers[index].name = trimmed
            session.speakers = speakers
        }
        currentSession = session
        do {
            sessionData = try library.save(session)
            history = library.load()
        } catch {
            fail("Имя изменено на экране, но не сохранено: \(error.localizedDescription)")
        }
    }

    func copyTranscript() {
        guard let session = currentSession else { return }
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(session.plainText(timestamps: true), forType: .string)
        status = "Расшифровка с таймкодами скопирована"
    }

    func copyCanvas() {
        guard !canvasMarkdown.isEmpty else { return }
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(canvasMarkdown, forType: .string)
        status = "Полотно в Markdown скопировано"
    }

    func exportJSON() {
        guard let session = currentSession else { return }
        save(data: sessionData ?? Data(), name: "\(safeName(session.displayName)).json", type: .json)
    }

    func exportTXT() {
        guard let session = currentSession else { return }
        save(data: Data(session.plainText(timestamps: true).utf8), name: "\(safeName(session.displayName)).txt", type: .plainText)
    }

    func exportSRT() {
        guard let session = currentSession else { return }
        save(data: Data(session.srt().utf8), name: "\(safeName(session.displayName)).srt", type: .srt)
    }

    func exportCanvasJSON() {
        guard let canvas = currentCanvas else { return }
        do {
            let encoder = JSONEncoder()
            encoder.keyEncodingStrategy = .convertToSnakeCase
            encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
            save(data: try encoder.encode(canvas), name: "discussion-canvas.json", type: .json)
        } catch { fail(error.localizedDescription) }
    }

    func exportCanvasMarkdown() {
        guard !canvasMarkdown.isEmpty else { return }
        save(data: Data(canvasMarkdown.utf8), name: "discussion-canvas.md", type: .plainText)
    }

    private func beginBusy() {
        isBusy = true
        processingProgress = nil
        errorMessage = nil
    }

    private func handle(_ event: [String: Any]) {
        guard let type = event["type"] as? String else { return }
        switch type {
        case "ready":
            engineVersion = event["version"] as? String ?? ""
            status = "Локальный движок готов. Загрузите модель или выберите файл."
        case "pong":
            engineVersion = event["version"] as? String ?? engineVersion
        case "status":
            status = event["message"] as? String ?? status
        case "model_ready":
            isBusy = false
            isModelReady = true
            status = "GigaAM готова. Всё распознавание выполняется на этом Mac."
        case "stream_started":
            isRecording = true
            if captureMode == .microphone {
                Task {
                    do {
                        try await microphone.start { [weak self] data in
                            self?.backend.send(["command": "audio", "audio_base64": data.base64EncodedString()])
                        }
                    } catch { self.captureFailed(error) }
                }
            } else {
                Task {
                    do {
                        try await systemAudio.start { [weak self] data in
                            self?.backend.send(["command": "audio", "audio_base64": data.base64EncodedString()])
                        }
                    } catch { self.captureFailed(error) }
                }
            }
        case "audio_progress":
            receivedSeconds = event["received_seconds"] as? Double ?? receivedSeconds
            inputPeak = event["input_peak"] as? Double ?? 0
            inputDB = event["input_db"] as? Double ?? -100
        case "partial":
            let full = event["full_text"] as? String ?? ""
            if !full.isEmpty { partialText = full }
        case "session":
            guard let payload = event["session"] else { return }
            do {
                let data = try JSONSerialization.data(withJSONObject: payload)
                let decoder = JSONDecoder()
                decoder.keyDecodingStrategy = .convertFromSnakeCase
                receiveSession(try decoder.decode(TranscriptSession.self, from: data), originalData: data)
            } catch { fail("Не удалось прочитать результат: \(error.localizedDescription)") }
        case "warning":
            status = event["message"] as? String ?? status
        case "progress":
            processingProgress = event["value"] as? Double
            if let value = processingProgress {
                status = "Разделяю голоса: \(Int(value * 100))%"
            }
        case "canvas":
            guard let payload = event["canvas"] else { return }
            do {
                let data = try JSONSerialization.data(withJSONObject: payload)
                let decoder = JSONDecoder()
                decoder.keyDecodingStrategy = .convertFromSnakeCase
                currentCanvas = try decoder.decode(DiscussionCanvas.self, from: data)
                canvasMarkdown = event["markdown"] as? String ?? ""
                isBusy = false
                processingProgress = nil
                selectedTab = 1
                status = "Полотно построено локально; выводы связаны с исходными репликами."
            } catch { fail("Не удалось прочитать полотно: \(error.localizedDescription)") }
        case "error":
            isRecording = false
            microphone.stop()
            systemAudio.stop()
            fail(event["message"] as? String ?? "Неизвестная ошибка движка")
        default:
            break
        }
    }

    private func receiveSession(_ session: TranscriptSession, originalData: Data) {
        isBusy = false
        isRecording = false
        microphone.stop()
        systemAudio.stop()
        recordingStartedAt = nil
        currentSession = session
        currentCanvas = nil
        canvasMarkdown = ""
        partialText = session.text
        selectedTab = 0
        do {
            sessionData = try library.save(session, originalData: originalData)
            history = library.load()
            status = "Расшифровка готова и сохранена в истории."
        } catch {
            sessionData = originalData
            status = "Расшифровка готова, но история недоступна: \(error.localizedDescription)"
        }
    }

    private func captureFailed(_ error: Error) {
        microphone.stop()
        systemAudio.stop()
        isRecording = false
        isBusy = false
        backend.send(["command": "cancel_stream"])
        fail("Захват звука остановлен: \(error.localizedDescription)")
    }

    private func save(data: Data, name: String, type: UTType) {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = name
        panel.allowedContentTypes = [type]
        guard panel.runModal() == .OK, let url = panel.url else { return }
        do {
            if data.isEmpty, let session = currentSession {
                let encoder = JSONEncoder()
                encoder.keyEncodingStrategy = .convertToSnakeCase
                encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
                try encoder.encode(session).write(to: url)
            } else {
                try data.write(to: url)
            }
            status = "Файл сохранён: \(url.lastPathComponent)"
        } catch { fail(error.localizedDescription) }
    }

    private func safeName(_ value: String) -> String {
        value.replacingOccurrences(of: "/", with: "-")
            .replacingOccurrences(of: ":", with: "-")
    }

    private func fail(_ message: String) {
        isBusy = false
        processingProgress = nil
        status = "Нужно вмешательство"
        errorMessage = message
        showError = true
    }
}

private extension UTType {
    static var srt: UTType { UTType(filenameExtension: "srt") ?? .plainText }
}
