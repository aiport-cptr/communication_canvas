import Foundation

enum BackendError: LocalizedError {
    case engineNotFound
    case invalidMessage

    var errorDescription: String? {
        switch self {
        case .engineNotFound:
            return "Не найден локальный движок. Выполните macos/Scripts/setup.sh и запустите macos/Scripts/run.sh."
        case .invalidMessage:
            return "Локальный движок вернул некорректное сообщение."
        }
    }
}

final class LocalBackend {
    var onEvent: (([String: Any]) -> Void)?

    private var process: Process?
    private var inputPipe: Pipe?
    private let writeQueue = DispatchQueue(label: "communication-canvas.backend-input")
    private let readLock = NSLock()
    private var readBuffer = Data()
    private var intentionalStop = false

    var isRunning: Bool { process?.isRunning ?? false }

    func start() throws {
        guard process == nil else { return }
        intentionalStop = false
        let engineRoot = try Self.resolveEngineRoot()
        let executable = ProcessInfo.processInfo.environment["CANVAS_PYTHON"] ?? {
            let localPython = engineRoot.deletingLastPathComponent()
                .appendingPathComponent(".venv/bin/python").path
            return FileManager.default.isExecutableFile(atPath: localPython) ? localPython : "python3"
        }()

        let process = Process()
        let input = Pipe()
        let output = Pipe()
        let errors = Pipe()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/env")
        process.arguments = [executable, "-m", "canvas_transcriber.service"]
        process.currentDirectoryURL = engineRoot
        var environment = ProcessInfo.processInfo.environment
        let sourcePath = engineRoot.appendingPathComponent("src").path
        environment["PYTHONPATH"] = [sourcePath, environment["PYTHONPATH"]]
            .compactMap { $0 }.joined(separator: ":")
        environment["PYTHONUNBUFFERED"] = "1"
        process.environment = environment
        process.standardInput = input
        process.standardOutput = output
        process.standardError = errors

        output.fileHandleForReading.readabilityHandler = { [weak self] handle in
            self?.consumeOutput(handle.availableData)
        }
        errors.fileHandleForReading.readabilityHandler = { handle in
            let data = handle.availableData
            if !data.isEmpty {
                FileHandle.standardError.write(data)
            }
        }
        process.terminationHandler = { [weak self] terminated in
            guard let self, !self.intentionalStop else { return }
            self.onEvent?([
                "type": "error",
                "message": "Локальный движок завершил работу (код \(terminated.terminationStatus)). Перезапустите приложение."
            ])
            self.process = nil
        }

        try process.run()
        self.process = process
        self.inputPipe = input
    }

    func send(_ request: [String: Any]) {
        guard let process, process.isRunning, let inputPipe,
              let body = try? JSONSerialization.data(withJSONObject: request) else { return }
        writeQueue.async {
            var data = body
            data.append(0x0A)
            do {
                try inputPipe.fileHandleForWriting.write(contentsOf: data)
            } catch {
                self.onEvent?(["type": "error", "message": "Не удалось отправить команду движку: \(error.localizedDescription)"])
            }
        }
    }

    func stop() {
        intentionalStop = true
        send(["command": "shutdown"])
        writeQueue.asyncAfter(deadline: .now() + 0.5) { [weak self] in
            guard let self, let process = self.process, process.isRunning else { return }
            process.terminate()
            self.process = nil
            self.inputPipe = nil
        }
    }

    private func consumeOutput(_ data: Data) {
        guard !data.isEmpty else { return }
        readLock.lock()
        readBuffer.append(data)
        while let newline = readBuffer.firstIndex(of: 0x0A) {
            let line = readBuffer.prefix(upTo: newline)
            readBuffer.removeSubrange(...newline)
            readLock.unlock()
            if let event = try? JSONSerialization.jsonObject(with: line) as? [String: Any] {
                onEvent?(event)
            } else if !line.isEmpty {
                onEvent?(["type": "error", "message": BackendError.invalidMessage.localizedDescription])
            }
            readLock.lock()
        }
        readLock.unlock()
    }

    private static func resolveEngineRoot() throws -> URL {
        let manager = FileManager.default
        if let configured = ProcessInfo.processInfo.environment["CANVAS_ENGINE_ROOT"] {
            let url = URL(fileURLWithPath: configured, isDirectory: true)
            if manager.fileExists(atPath: url.appendingPathComponent("src").path) { return url }
        }
        let repositoryFromBundle = Bundle.main.bundleURL
            .deletingLastPathComponent()
            .deletingLastPathComponent()
        let bundledCandidate = repositoryFromBundle.appendingPathComponent("engine", isDirectory: true)
        if manager.fileExists(atPath: bundledCandidate.appendingPathComponent("src").path) {
            return bundledCandidate
        }
        let currentCandidate = URL(fileURLWithPath: manager.currentDirectoryPath, isDirectory: true)
            .appendingPathComponent("engine", isDirectory: true)
        if manager.fileExists(atPath: currentCandidate.appendingPathComponent("src").path) {
            return currentCandidate
        }
        throw BackendError.engineNotFound
    }
}
