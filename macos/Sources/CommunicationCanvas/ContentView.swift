import SwiftUI

struct ContentView: View {
    @EnvironmentObject private var model: AppViewModel

    var body: some View {
        VStack(spacing: 0) {
            header
            Divider()
            controls
            if model.isBusy {
                Divider()
                busyProgress
            }
            Divider()
            workspaceView
            Divider()
            footer
        }
        .frame(minWidth: 760, minHeight: 580)
        .background(Color(nsColor: .windowBackgroundColor))
        .onDisappear { model.shutdown() }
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

                Text("WAV, MP3, M4A, FLAC, OGG, MP4, MOV и другие форматы через FFmpeg")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
        }
        .padding(.horizontal, 20)
        .padding(.vertical, 16)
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
                }

                ProgressView()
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
                    if model.transcript.isEmpty {
                        Text(model.modelReady
                             ? "Выберите источник и начните запись или загрузите файл. Речь появится здесь по мере распознавания."
                             : "Инициализируется локальная модель. Это может занять несколько минут при первом запуске.")
                            .foregroundStyle(.secondary)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .padding(.top, 8)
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
