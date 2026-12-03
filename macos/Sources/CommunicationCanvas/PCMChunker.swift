import Foundation

/// Serializes arbitrary capture buffers into 160 ms float32 mono packets.
final class PCMChunker {
    static let packetSize = 2560 * MemoryLayout<Float>.size
    private let lock = NSLock()
    private var pending = Data()

    func reset() {
        lock.lock()
        pending.removeAll(keepingCapacity: true)
        lock.unlock()
    }

    func append(_ data: Data) -> [Data] {
        lock.lock()
        defer { lock.unlock() }
        pending.append(data)
        var packets: [Data] = []
        while pending.count >= Self.packetSize {
            packets.append(Data(pending.prefix(Self.packetSize)))
            pending.removeFirst(Self.packetSize)
        }
        return packets
    }

    func flush() -> Data? {
        lock.lock()
        defer { lock.unlock() }
        guard !pending.isEmpty, pending.count % MemoryLayout<Float>.size == 0 else {
            pending.removeAll()
            return nil
        }
        let remainder = pending
        pending.removeAll(keepingCapacity: false)
        return remainder
    }
}
