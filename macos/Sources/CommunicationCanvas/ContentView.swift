import SwiftUI

struct ContentView: View {
    @EnvironmentObject private var model: AppViewModel

    var body: some View {
        VStack(spacing: 0) {
            header
            Divider()
            controls
            Divider()
            transcriptView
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
                Text("Локальная расшифровка · GigaAM v4")
                    .font(.callout)
                    .foregroundStyle(.secondary)
            }
            Spacer()
            if model.isRecording {
                Label(formattedElapsed, systemImage: "record.circle")
                    .foregroundStyle(.red)
                    .monospacedDigit()
            } else if model.isBusy {
                ProgressView()
                    .controlSize(.small)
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

                Text("WAV, MP3, M4A, FLAC, OGG, MP4, MOV и другие форматы через FFmpeg")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
        }
        .padding(.horizontal, 20)
        .padding(.vertical, 16)
    }

    private var transcriptView: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("Расшифровка")
                    .font(.headline)
                Spacer()
                if model.currentSession != nil {
                    Button("JSON") { model.export(.json) }
                    Button("TXT") { model.export(.txt) }
                    Button("SRT") { model.export(.srt) }
                }
            }
            .padding(.horizontal, 20)
            .padding(.top, 16)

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
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }

    private var footer: some View {
        HStack(spacing: 8) {
            Image(systemName: "lock.shield")
                .foregroundStyle(.secondary)
            Text(model.status)
                .foregroundStyle(.secondary)
                .lineLimit(2)
            Spacer()
            Text("Аудио не отправляется в облако")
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
}
