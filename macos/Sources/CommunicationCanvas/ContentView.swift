import SwiftUI

struct ContentView: View {
    @StateObject private var model = AppViewModel()

    var body: some View {
        HStack(spacing: 0) {
            historySidebar
            Divider()
            VStack(spacing: 0) {
                header
                Divider()
                HStack(spacing: 18) {
                    inputPanel
                    Divider()
                    resultPanel
                }
                .padding(18)
            }
        }
        .frame(minWidth: 1060, minHeight: 620)
        .background(Color(nsColor: .windowBackgroundColor))
        .alert("Ошибка", isPresented: $model.showError) {
            Button("Понятно", role: .cancel) {}
        } message: {
            Text(model.errorMessage ?? "")
        }
        .onReceive(Timer.publish(every: 0.2, on: .main, in: .common).autoconnect()) { _ in
            // TimelineView below performs visible updates; this receiver keeps recording state observable.
        }
    }

    private var historySidebar: some View {
        VStack(alignment: .leading, spacing: 12) {
            Label("История", systemImage: "clock.arrow.circlepath")
                .font(.headline)
            Text("Только JSON, без копий аудио")
                .font(.caption)
                .foregroundStyle(.secondary)
            if model.history.isEmpty {
                Spacer()
                Text("Завершённые расшифровки появятся здесь. Нажмите на запись, чтобы открыть её повторно.")
                    .font(.callout)
                    .foregroundStyle(.secondary)
                Spacer()
            } else {
                List(model.history, selection: Binding(
                    get: { model.currentSession?.id },
                    set: { id in
                        if let session = model.history.first(where: { $0.id == id }) {
                            model.selectSession(session)
                        }
                    }
                )) { session in
                    VStack(alignment: .leading, spacing: 4) {
                        Text(session.displayName).lineLimit(2)
                        HStack {
                            Text(session.createdAt.prefix(10))
                            Spacer()
                            Text(Clock.short(session.duration))
                        }
                        .font(.caption)
                        .foregroundStyle(.secondary)
                    }
                    .padding(.vertical, 4)
                    .tag(session.id)
                    .contextMenu {
                        Button("Удалить из истории", role: .destructive) {
                            model.deleteSession(session)
                        }
                    }
                }
                .listStyle(.inset)
            }
        }
        .padding(14)
        .frame(width: 235)
        .background(Color(nsColor: .controlBackgroundColor).opacity(0.45))
    }

    private var header: some View {
        HStack(spacing: 12) {
            Image(systemName: "waveform.and.mic")
                .font(.title2)
                .foregroundStyle(.tint)
            VStack(alignment: .leading, spacing: 2) {
                Text("Полотно коммуникации").font(.headline)
                Text(model.status).font(.callout).foregroundStyle(.secondary).lineLimit(2)
            }
            Spacer()
            if model.isBusy {
                if let progress = model.processingProgress {
                    ProgressView(value: progress).frame(width: 160)
                    Text("\(Int(progress * 100))%").monospacedDigit().foregroundStyle(.secondary)
                } else {
                    ProgressView().controlSize(.small)
                }
            }
            Circle()
                .fill(model.isModelReady ? .green : .orange)
                .frame(width: 8, height: 8)
            Text(model.isModelReady ? "GigaAM готова" : "Модель не загружена")
                .font(.caption)
                .foregroundStyle(.secondary)
        }
        .padding(.horizontal, 20)
        .padding(.vertical, 14)
    }

    private var inputPanel: some View {
        VStack(alignment: .leading, spacing: 16) {
            Text("Источник").font(.title3).weight(.semibold)
            Picker("Источник", selection: $model.captureMode) {
                ForEach(AppViewModel.CaptureMode.allCases) { mode in
                    Text(mode.rawValue).tag(mode)
                }
            }
            .pickerStyle(.segmented)
            .disabled(model.isRecording || model.isBusy)

            GroupBox {
                VStack(alignment: .leading, spacing: 12) {
                    Label("Расшифровать файл", systemImage: "doc.badge.plus")
                        .font(.headline)
                    Text("Аудио и видео, которые читает FFmpeg. Длинные записи делятся через GigaAM VAD.")
                        .font(.callout)
                        .foregroundStyle(.secondary)
                    Toggle("Разделять голоса", isOn: $model.diarizeFiles)
                        .disabled(model.isBusy || model.isRecording)
                    if model.diarizeFiles {
                        Text("После расшифровки модель определит смену говорящих. При первом использовании скачает модели sherpa-onnx.")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                    Button(action: model.chooseFile) {
                        Label("Выбрать файл…", systemImage: "folder")
                            .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.borderedProminent)
                    .disabled(model.isRecording || model.isBusy)
                }
                .padding(6)
            }

            GroupBox {
                VStack(alignment: .leading, spacing: 12) {
                    Label("Записать обсуждение", systemImage: "record.circle")
                        .font(.headline)
                    Text(model.captureMode == .system
                         ? "Потребуется разрешение на запись экрана. Захватывается только звук."
                         : "Потребуется разрешение на микрофон. Промежуточный текст появляется по мере речи.")
                        .font(.callout)
                        .foregroundStyle(.secondary)
                    if model.isRecording { recordingProgress }
                    HStack {
                        Button(action: model.toggleRecording) {
                            Label(model.isRecording ? "Завершить" : "Начать запись",
                                  systemImage: model.isRecording ? "stop.fill" : "mic.fill")
                        }
                        .buttonStyle(.borderedProminent)
                        .tint(model.isRecording ? .red : .accentColor)
                        .disabled(!model.isRecording && (!model.isModelReady || model.isBusy))
                        if model.isRecording {
                            Button("Отменить", role: .cancel, action: model.cancelRecording)
                        }
                    }
                    if !model.isModelReady {
                        Button("Загрузить GigaAM", action: model.loadModel)
                            .disabled(model.isBusy)
                    }
                }
                .padding(6)
            }

            Text("Язык по умолчанию: русский. Диаризация доступна для файлов; для микрофона пока сохраняется единый поток.")
                .font(.caption)
                .foregroundStyle(.secondary)
            Spacer()
            Label("Без облака: аудио не покидает Mac", systemImage: "lock.shield")
                .font(.caption)
                .foregroundStyle(.secondary)
        }
        .frame(width: 310)
    }

    private var recordingProgress: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Circle().fill(.red).frame(width: 8, height: 8)
                Text(Clock.short(model.receivedSeconds)).monospacedDigit().font(.headline)
                Spacer()
                Text(String(format: "%.0f dB", model.inputDB))
                    .font(.caption.monospacedDigit())
                    .foregroundStyle(.secondary)
            }
            ProgressView(value: min(1, max(0, (model.inputDB + 60) / 60)))
                .tint(model.inputDB < -50 ? .orange : .green)
            if model.receivedSeconds >= 3 && model.inputDB < -50 {
                Label("На входе почти тишина. Проверьте выбранный микрофон и разрешение macOS.", systemImage: "exclamationmark.triangle")
                    .font(.caption)
                    .foregroundStyle(.orange)
            }
        }
        .padding(10)
        .background(.quaternary.opacity(0.35), in: RoundedRectangle(cornerRadius: 8))
    }

    private var resultPanel: some View {
        VStack(alignment: .leading, spacing: 10) {
            Picker("Результат", selection: $model.selectedTab) {
                Text("Расшифровка").tag(0)
                Text("Полотно").tag(1)
            }
            .pickerStyle(.segmented)
            if model.selectedTab == 0 { transcriptView } else { canvasView }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }

    private var transcriptView: some View {
        VStack(alignment: .leading, spacing: 10) {
            if let session = model.currentSession {
                if let warnings = session.warnings, !warnings.isEmpty {
                    ForEach(warnings, id: \.self) { warning in
                        Label(warning, systemImage: "exclamationmark.triangle")
                            .font(.caption)
                            .foregroundStyle(.orange)
                    }
                }
                if let speakers = session.speakers, !speakers.isEmpty {
                    speakerEditor(speakers)
                }
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 10) {
                        ForEach(session.segments) { segment in
                            VStack(alignment: .leading, spacing: 4) {
                                HStack {
                                    Text(Clock.short(segment.start))
                                        .font(.caption.monospacedDigit())
                                        .foregroundStyle(.secondary)
                                    if let speaker = session.speakerName(for: segment) {
                                        Text(speaker).font(.caption.weight(.semibold)).foregroundStyle(.tint)
                                    }
                                }
                                Text(segment.text).textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading)
                            }
                        }
                    }
                    .padding(4)
                }
                HStack {
                    Button("Копировать", action: model.copyTranscript)
                    Spacer()
                    Button("JSON", action: model.exportJSON)
                    Button("TXT", action: model.exportTXT)
                    Button("SRT", action: model.exportSRT)
                    Button("Построить полотно", action: model.buildCanvas)
                        .buttonStyle(.borderedProminent)
                        .disabled(model.isBusy || model.isRecording)
                }
            } else {
                ScrollView {
                    Text(model.partialText.isEmpty
                         ? "Здесь появятся промежуточный текст и готовая расшифровка с таймкодами.\n\nПосле завершения можно построить полотно: темы, решения, вопросы, действия и возвраты — с цитатами-доказательствами."
                         : model.partialText)
                        .textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(4)
                }
            }
        }
    }

    private func speakerEditor(_ speakers: [TranscriptSpeaker]) -> some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack {
                ForEach(speakers) { speaker in
                    HStack(spacing: 5) {
                        Image(systemName: "person.wave.2")
                        SpeakerNameField(name: speaker.name) { model.renameSpeaker(speaker, name: $0) }
                            .frame(width: 115)
                    }
                }
            }
        }
    }

    private var canvasView: some View {
        VStack(alignment: .leading, spacing: 10) {
            if let canvas = model.currentCanvas {
                Text(canvas.summary).font(.callout).textSelection(.enabled)
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 12) {
                        ForEach(canvas.topics) { topic in
                            GroupBox {
                                VStack(alignment: .leading, spacing: 7) {
                                    HStack {
                                        Text(topic.title).font(.headline)
                                        Spacer()
                                        StatusBadge(status: topic.status)
                                    }
                                    Text(topic.summary).font(.callout).textSelection(.enabled)
                                    Text("\(Clock.short(topic.start))–\(Clock.short(topic.end)) · \(topic.segmentIds.joined(separator: ", "))")
                                        .font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                                    ForEach(canvas.items.filter { $0.topicId == topic.id }) { item in
                                        VStack(alignment: .leading, spacing: 3) {
                                            HStack {
                                                ItemBadge(kind: item.kind)
                                                StatusBadge(status: item.status)
                                            }
                                            Text(item.text).font(.callout).textSelection(.enabled)
                                            if let evidence = item.evidence.first {
                                                Text("Доказательство: \(evidence.segmentId), \(Clock.short(evidence.start))–\(Clock.short(evidence.end))")
                                                    .font(.caption).foregroundStyle(.secondary)
                                            }
                                        }
                                        .padding(.top, 4)
                                    }
                                }
                                .padding(4)
                            }
                        }
                        if !canvas.transitions.isEmpty {
                            GroupBox("Переходы и возвраты") {
                                VStack(alignment: .leading, spacing: 6) {
                                    ForEach(canvas.transitions) { transition in
                                        Text("\(transition.kind == "return" ? "↩ Возврат" : "→ Переход"): \(transition.fromTopicId) → \(transition.toTopicId) (\(transition.segmentId))")
                                            .font(.caption).textSelection(.enabled)
                                    }
                                }
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .padding(4)
                            }
                        }
                        GroupBox("Независимые интерпретации агентов") {
                            VStack(alignment: .leading, spacing: 10) {
                                ForEach(canvas.interpretations) { interpretation in
                                    Text("\(interpretation.agentId) · \(interpretation.lens)").font(.subheadline).weight(.semibold)
                                    Text(interpretation.summary).font(.caption).foregroundStyle(.secondary)
                                    ForEach(Array(interpretation.observations.enumerated()), id: \.offset) { _, observation in
                                        Text("• \(observation.statement)").font(.callout).textSelection(.enabled)
                                    }
                                }
                            }
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .padding(4)
                        }
                        GroupBox("Табло различий представлений") {
                            VStack(alignment: .leading, spacing: 6) {
                                ForEach(canvas.awarenessBoard.limitations, id: \.self) { item in
                                    Label(item, systemImage: "exclamationmark.triangle").font(.caption)
                                }
                                ForEach(canvas.awarenessBoard.hypotheses) { hypothesis in
                                    Text(hypothesis.statement).font(.callout)
                                    Text("Доказательства: \(hypothesis.evidenceSegmentIds.joined(separator: ", "))")
                                        .font(.caption).foregroundStyle(.secondary)
                                    ForEach(hypothesis.alternativeExplanations, id: \.self) { alternative in
                                        Text("Альтернатива: \(alternative)").font(.caption)
                                    }
                                }
                            }
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .padding(4)
                        }
                        if !canvas.warnings.isEmpty {
                            GroupBox("Ограничения анализа") {
                                VStack(alignment: .leading, spacing: 5) {
                                    ForEach(canvas.warnings, id: \.self) { warning in
                                        Text("• \(warning)").font(.caption)
                                    }
                                }
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .padding(4)
                            }
                        }
                    }
                    .padding(4)
                }
                HStack {
                    Button("Копировать Markdown", action: model.copyCanvas)
                    Spacer()
                    Button("Экспорт JSON", action: model.exportCanvasJSON)
                    Button("Экспорт Markdown", action: model.exportCanvasMarkdown)
                }
            } else {
                ContentUnavailableView(
                    "Полотно ещё не построено",
                    systemImage: "point.3.connected.trianglepath.dotted",
                    description: Text("Сначала завершите расшифровку, затем нажмите «Построить полотно». Для улучшенного разбора можно локально запустить Ollama с qwen3:8b; без неё сработает базовый анализ.")
                )
            }
        }
    }
}

struct SpeakerNameField: View {
    @State private var value: String
    let onCommit: (String) -> Void

    init(name: String, onCommit: @escaping (String) -> Void) {
        _value = State(initialValue: name)
        self.onCommit = onCommit
    }

    var body: some View {
        TextField("Имя", text: $value, onCommit: { onCommit(value) })
            .textFieldStyle(.roundedBorder)
    }
}

struct ItemBadge: View {
    let kind: String
    var body: some View {
        let label = switch kind {
        case "decision": "Решение"
        case "question": "Вопрос"
        case "action": "Действие"
        default: kind
        }
        Text(label).font(.caption2.weight(.semibold))
            .padding(.horizontal, 6).padding(.vertical, 2)
            .background(.blue.opacity(0.12), in: Capsule())
    }
}

struct StatusBadge: View {
    let status: String
    var body: some View {
        Text(status).font(.caption2)
            .padding(.horizontal, 6).padding(.vertical, 2)
            .background(.secondary.opacity(0.12), in: Capsule())
    }
}
