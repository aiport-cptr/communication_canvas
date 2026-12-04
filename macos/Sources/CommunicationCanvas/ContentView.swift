import SwiftUI

struct ContentView: View {
    @EnvironmentObject private var model: AppViewModel

    var body: some View {
        HStack(spacing: 0) {
            historySidebar
            Divider()
            VStack(spacing: 0) {
                header
                Divider()
                controls
                if model.isBusy {
                    Divider()
                    busyProgress
                } else if model.isRecording {
                    Divider()
                    recordingProgress
                }
                Divider()
                workspaceView
                Divider()
                footer
            }
        }
        .frame(minWidth: 1060, minHeight: 620)
        .background(Color(nsColor: .windowBackgroundColor))
        .onDisappear { model.shutdown() }
    }

    private var historySidebar: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("История")
                    .font(.headline)
                Spacer()
                Text("\(model.history.count)")
                    .font(.caption.monospacedDigit())
                    .foregroundStyle(.secondary)
            }
            .padding(.top, 20)

            if model.history.isEmpty {
                Text("Завершённые расшифровки появятся здесь. JSON сохраняется локально; аудио не копируется.")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer()
            } else {
                ScrollView {
                    LazyVStack(spacing: 6) {
                        ForEach(model.history, id: \.id) { session in
                            Button {
                                model.selectSession(session)
                            } label: {
                                HStack(alignment: .top, spacing: 9) {
                                    Image(systemName: session.source["kind"] == "file" ? "doc" : "mic")
                                        .foregroundStyle(.secondary)
                                        .frame(width: 16)
                                    VStack(alignment: .leading, spacing: 4) {
                                        Text(historyName(session))
                                            .font(.callout.weight(.medium))
                                            .lineLimit(2)
                                            .multilineTextAlignment(.leading)
                                        HStack(spacing: 6) {
                                            Text(String(session.createdAt.prefix(10)))
                                            Text(duration(session.duration))
                                        }
                                        .font(.caption2.monospacedDigit())
                                        .foregroundStyle(.secondary)
                                    }
                                    Spacer(minLength: 0)
                                }
                                .padding(9)
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .background(
                                    model.currentSession?.id == session.id
                                        ? Color.accentColor.opacity(0.16)
                                        : Color.clear
                                )
                                .clipShape(RoundedRectangle(cornerRadius: 7))
                            }
                            .buttonStyle(.plain)
                            .disabled(model.isBusy || model.isRecording)
                            .contextMenu {
                                Button("Удалить из истории", role: .destructive) {
                                    model.deleteSession(session)
                                }
                            }
                        }
                    }
                    .padding(.bottom, 12)
                }
            }
        }
        .padding(.horizontal, 12)
        .frame(width: 238)
        .frame(maxHeight: .infinity)
        .background(Color(nsColor: .controlBackgroundColor))
    }

    private var header: some View {
        HStack(alignment: .center, spacing: 12) {
            Image(systemName: "waveform.circle.fill")
                .font(.system(size: 34))
                .foregroundStyle(.tint)
            VStack(alignment: .leading, spacing: 3) {
                Text("Communication Canvas")
                    .font(.title2.weight(.semibold))
                Text("Локальная расшифровка и полотно · GigaAM v4")
                    .font(.callout)
                    .foregroundStyle(.secondary)
            }
            Spacer()
            if model.isRecording {
                Label(formattedElapsed, systemImage: "record.circle")
                    .foregroundStyle(.red)
                    .monospacedDigit()
            }
        }
        .padding(20)
    }

    private var controls: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack(spacing: 12) {
                Picker("Источник", selection: $model.selectedSource) {
                    ForEach(AppViewModel.CaptureSource.allCases) { source in
                        Text(source.title).tag(source)
                    }
                }
                .frame(width: 245)
                .disabled(model.isBusy || model.isRecording)

                Picker("Задержка", selection: $model.futureContext) {
                    Text("160 мс").tag(160)
                    Text("320 мс").tag(320)
                    Text("640 мс").tag(640)
                }
                .frame(width: 205)
                .disabled(model.isBusy || model.isRecording)
                .help("Меньше задержка — быстрее ответ. Больше — больше контекста модели.")

                Spacer()
                Button {
                    model.toggleRecording()
                } label: {
                    Label(
                        model.isRecording ? "Остановить" : "Начать запись",
                        systemImage: model.isRecording ? "stop.fill" : "mic.fill"
                    )
                    .frame(minWidth: 112)
                }
                .keyboardShortcut(.return, modifiers: [.command])
                .buttonStyle(.borderedProminent)
                .tint(model.isRecording ? .red : .accentColor)
                .disabled(!model.modelReady || (model.isBusy && !model.isRecording))
            }

            HStack(spacing: 10) {
                Button {
                    model.chooseAndTranscribeFile()
                } label: {
                    Label("Расшифровать файл…", systemImage: "doc.badge.plus")
                }
                .disabled(!model.modelReady || model.isBusy || model.isRecording)

                if model.currentSession != nil {
                    Button {
                        model.buildCanvas()
                    } label: {
                        Label("Построить полотно", systemImage: "list.bullet.indent")
                    }
                    .disabled(model.isBusy || model.isRecording)
                }

                Spacer()
                Toggle("Разделять голоса", isOn: $model.diarizeFiles)
                    .disabled(model.isBusy || model.isRecording)
                    .help("Только для файлов. После расшифровки локальная модель определит спикеров; при первом запуске скачаются дополнительные модели.")
            }

            Text("WAV, MP3, M4A, FLAC, OGG, MP4, MOV и другие форматы через FFmpeg")
                .font(.caption)
                .foregroundStyle(.secondary)
        }
        .padding(.horizontal, 20)
        .padding(.vertical, 16)
    }

    private var recordingProgress: some View {
        HStack(spacing: 14) {
            Image(systemName: "mic.fill")
                .font(.title2)
                .foregroundStyle(.red)
                .accessibilityHidden(true)

            VStack(alignment: .leading, spacing: 8) {
                HStack {
                    Text(model.selectedSource == .microphone ? "Идёт запись микрофона" : "Идёт запись системного звука")
                        .font(.headline)
                    Spacer()
                    Text("Получено: \(formattedElapsed)")
                        .font(.callout.monospacedDigit())
                        .foregroundStyle(.secondary)
                }
                ProgressView(value: normalizedInputLevel)
                    .progressViewStyle(.linear)
                    .tint(model.inputDB < -50 ? .orange : .green)
                    .accessibilityLabel("Уровень входного звука")
                Text(inputDiagnostic)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(.horizontal, 20)
        .padding(.vertical, 14)
    }

    private var busyProgress: some View {
        HStack(spacing: 14) {
            Image(systemName: "waveform")
                .font(.title2)
                .foregroundStyle(.tint)
                .accessibilityHidden(true)

            VStack(alignment: .leading, spacing: 8) {
                HStack(alignment: .firstTextBaseline, spacing: 12) {
                    Text(model.status)
                        .font(.headline)
                        .fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: 8)
                    TimelineView(.periodic(from: model.busyStartedAt ?? Date(), by: 1)) { timeline in
                        Text("Прошло: \(formattedBusyElapsed(at: timeline.date))")
                            .font(.callout.monospacedDigit())
                            .foregroundStyle(.secondary)
                    }
                    if let progress = model.processingProgress {
                        Text("\(Int((progress * 100).rounded()))%")
                            .font(.callout.monospacedDigit())
                            .foregroundStyle(.secondary)
                    }
                }

                Group {
                    if let progress = model.processingProgress {
                        ProgressView(value: progress)
                    } else {
                        ProgressView()
                    }
                }
                .progressViewStyle(.linear)
                .frame(maxWidth: .infinity)
                .accessibilityLabel("Процесс выполняется")

                Text(model.modelReady
                     ? "Обработка идёт. Длинные файлы могут требовать заметного времени — не закрывайте приложение."
                     : "При первом запуске скачивается и загружается модель — не закрывайте приложение.")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(.horizontal, 20)
        .padding(.vertical, 14)
        .background(Color.accentColor.opacity(0.06))
    }

    private var workspaceView: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Picker("Рабочая область", selection: $model.workspaceTab) {
                    ForEach(AppViewModel.WorkspaceTab.allCases) { tab in
                        Text(tab.title).tag(tab)
                    }
                }
                .pickerStyle(.segmented)
                .frame(width: 280)

                Spacer()
                if model.workspaceTab == .transcript, model.currentSession != nil {
                    Button("JSON") { model.export(.json) }
                    Button("TXT") { model.export(.txt) }
                    Button("SRT") { model.export(.srt) }
                } else if model.workspaceTab == .canvas, model.hasCanvas {
                    Button("Markdown") { model.exportCanvas(.markdown) }
                    Button("JSON") { model.exportCanvas(.json) }
                }
            }
            .padding(.horizontal, 20)
            .padding(.top, 16)

            if model.workspaceTab == .transcript {
                transcriptContent
            } else {
                canvasContent
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }

    private var transcriptContent: some View {
        ScrollViewReader { proxy in
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    if let warnings = model.currentSession?.warnings, !warnings.isEmpty {
                        VStack(alignment: .leading, spacing: 6) {
                            ForEach(warnings, id: \.self) { warning in
                                Label(warning, systemImage: "exclamationmark.triangle")
                                    .font(.caption)
                                    .foregroundStyle(.orange)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                        .padding(12)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(Color.orange.opacity(0.08))
                        .clipShape(RoundedRectangle(cornerRadius: 7))
                    }

                    if model.transcript.isEmpty {
                        Text(model.modelReady
                             ? "Выберите источник и начните запись или загрузите файл. Речь появится здесь по мере распознавания."
                             : "Инициализируется локальная модель. Это может занять несколько минут при первом запуске.")
                            .foregroundStyle(.secondary)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .padding(.top, 8)
                    } else if let session = model.currentSession,
                              let speakers = session.speakers, !speakers.isEmpty {
                        VStack(alignment: .leading, spacing: 10) {
                            Text("Имена спикеров")
                                .font(.headline)
                            ForEach(speakers) { speaker in
                                HStack {
                                    Circle()
                                        .fill(speakerColor(speaker.id))
                                        .frame(width: 9, height: 9)
                                    TextField(
                                        "Имя спикера",
                                        text: Binding(
                                            get: { speaker.name },
                                            set: { model.renameSpeaker(speaker.id, to: $0) }
                                        )
                                    )
                                    .textFieldStyle(.roundedBorder)
                                    .frame(maxWidth: 280)
                                }
                            }
                            Text("Разделение по голосам — автоматическая оценка. Проверяйте спорные реплики по записи.")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }

                        VStack(alignment: .leading, spacing: 14) {
                            ForEach(Array(session.segments.enumerated()), id: \.offset) { _, segment in
                                HStack(alignment: .top, spacing: 12) {
                                    Text(shortTime(segment.start))
                                        .font(.caption.monospacedDigit())
                                        .foregroundStyle(.secondary)
                                        .frame(width: 44, alignment: .leading)
                                    VStack(alignment: .leading, spacing: 4) {
                                        Text(speakerName(session, segment.speakerId))
                                            .font(.caption.weight(.semibold))
                                            .foregroundStyle(speakerColor(segment.speakerId))
                                        Text(segment.text)
                                            .font(.system(size: 17))
                                            .lineSpacing(5)
                                            .textSelection(.enabled)
                                    }
                                }
                            }
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                    } else {
                        Text(model.transcript)
                            .font(.system(size: 17))
                            .lineSpacing(6)
                            .textSelection(.enabled)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    Color.clear.frame(height: 1).id("bottom")
                }
                .padding(.horizontal, 20)
                .padding(.bottom, 20)
            }
            .onChange(of: model.transcript) { _ in
                withAnimation(.easeOut(duration: 0.15)) {
                    proxy.scrollTo("bottom", anchor: .bottom)
                }
            }
        }
    }

    private var canvasContent: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                if model.hasCanvas {
                    Text(model.canvasMarkdown)
                        .font(.system(size: 15))
                        .lineSpacing(5)
                        .textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading)
                } else {
                    Label("Полотно ещё не построено", systemImage: "list.bullet.indent")
                        .font(.headline)
                    Text("После расшифровки нажмите «Построить полотно». Отчёт покажет темы, решения, вопросы, действия, переходы и интерпретации агентов со ссылками на исходные сегменты.")
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .padding(.horizontal, 20)
            .padding(.vertical, 12)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private var footer: some View {
        HStack(spacing: 8) {
            Image(systemName: "lock.shield")
                .foregroundStyle(.secondary)
            Text(model.status)
                .foregroundStyle(.secondary)
                .lineLimit(2)
            Spacer()
            Text("Аудио и анализ остаются на Mac")
                .font(.caption)
                .foregroundStyle(.secondary)
        }
        .padding(.horizontal, 20)
        .padding(.vertical, 12)
    }

    private func historyName(_ session: TranscriptSession) -> String {
        session.source["name"] ?? (session.source["kind"] == "microphone" ? "Запись микрофона" : "Запись звука")
    }

    private func duration(_ value: Double) -> String {
        let seconds = max(0, Int(value.rounded()))
        return String(format: "%02d:%02d", seconds / 60, seconds % 60)
    }

    private func shortTime(_ value: Double) -> String {
        let seconds = max(0, Int(value))
        return String(format: "%02d:%02d", seconds / 60, seconds % 60)
    }

    private func speakerName(_ session: TranscriptSession, _ speakerId: String?) -> String {
        guard let speakerId else { return "Не определён" }
        return session.speakers?.first(where: { $0.id == speakerId })?.name ?? speakerId
    }

    private func speakerColor(_ speakerId: String?) -> Color {
        let colors: [Color] = [.blue, .green, .orange, .pink, .purple, .teal, .indigo, .mint]
        guard let speakerId,
              let number = Int(speakerId.split(separator: "-").last ?? "") else {
            return .secondary
        }
        return colors[number % colors.count]
    }

    private var normalizedInputLevel: Double {
        min(1, max(0, (model.inputDB + 60) / 45))
    }

    private var inputDiagnostic: String {
        if model.elapsed < 3 {
            return "Счётчик показывает звук, фактически полученный движком. Говорите в выбранный микрофон."
        }
        if model.inputDB < -50 {
            return "Почти нет входного сигнала. Проверьте выбранный микрофон в Настройках macOS, разрешение доступа и громкость входа."
        }
        return "Входной сигнал получается. Русская речь распознаётся локально; текст появляется после завершения слов."
    }

    private var formattedElapsed: String {
        let seconds = max(0, Int(model.elapsed))
        return String(format: "%02d:%02d", seconds / 60, seconds % 60)
    }

    private func formattedBusyElapsed(at date: Date) -> String {
        guard let startedAt = model.busyStartedAt else { return "00:00" }
        let seconds = max(0, Int(date.timeIntervalSince(startedAt)))
        if seconds >= 3600 {
            return String(format: "%d:%02d:%02d", seconds / 3600, (seconds / 60) % 60, seconds % 60)
        }
        return String(format: "%02d:%02d", seconds / 60, seconds % 60)
    }
}
