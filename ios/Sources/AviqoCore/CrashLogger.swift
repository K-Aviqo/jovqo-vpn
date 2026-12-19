// CrashLogger.swift
// Aviqo v4.1 for iOS — Author: K总
// Local-only crash and diagnostic logger.
// Writes strictly to the local App Group / Documents Logs/crashes/ directory.
// ZERO network uploads, ZERO device IDs/IDFA, ZERO third-party crash SDKs.

import Darwin
import Foundation

public struct CrashLogEntry: Identifiable, Hashable, Sendable {
    public let id: String
    public let fileURL: URL
    public let fileName: String
    public let modifiedAt: Date
    public let sizeBytes: Int
}

public final class LocalCrashLogger {
    public static let shared = LocalCrashLogger()
    private static var crashDirectoryPathCString: UnsafeMutablePointer<CChar>?

    private init() {}

    public func crashDirectory() -> URL {
        let base: URL
        if let groupURL = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: AviqoBrand.appGroupIdentifier) {
            base = groupURL
        } else {
            base = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask).first
                ?? URL(fileURLWithPath: NSTemporaryDirectory())
        }
        let dir = base.appendingPathComponent("Logs/crashes", isDirectory: true)
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir
    }

    /// Installs uncaught Objective-C exception and POSIX fatal signal handlers (local file only).
    public func install() {
        let dir = crashDirectory()
        if let prev = Self.crashDirectoryPathCString {
            free(prev)
        }
        Self.crashDirectoryPathCString = strdup(dir.path)

        NSSetUncaughtExceptionHandler { exception in
            let report = """
            === Aviqo iOS Local Crash Report (NEVER UPLOADED) ===
            App: \(AviqoBrand.appName) \(AviqoBrand.version) (Author: \(AviqoBrand.author))
            Timestamp: \(ISO8601DateFormatter().string(from: Date()))
            Type: NSException
            Name: \(exception.name.rawValue)
            Reason: \(exception.reason ?? "N/A")
            Stack:
            \(exception.callStackSymbols.joined(separator: "\n"))
            """
            LocalCrashLogger.shared.writeReport(prefix: "exception", content: report)
        }

        let fatalSignals: [Int32] = [SIGABRT, SIGILL, SIGSEGV, SIGFPE, SIGBUS, SIGPIPE]
        for sig in fatalSignals {
            signal(sig, aviQoPosixSignalHandler)
        }
    }

    @discardableResult
    public func writeReport(prefix: String = "manual", content: String) -> URL? {
        let formatter = DateFormatter()
        formatter.dateFormat = "yyyyMMdd_HHmmss"
        let fileName = "aviqo_ios_\(prefix)_\(formatter.string(from: Date())).log"
        let fileURL = crashDirectory().appendingPathComponent(fileName)
        do {
            try content.write(to: fileURL, atomically: true, encoding: .utf8)
            pruneOldReports(maxKeep: 30)
            return fileURL
        } catch {
            return nil
        }
    }

    public func recordDiagnosticNote(_ message: String) -> URL? {
        let report = """
        === Aviqo iOS Local Diagnostic Log (NEVER UPLOADED) ===
        App: \(AviqoBrand.appName) \(AviqoBrand.version) (Author: \(AviqoBrand.author))
        Timestamp: \(ISO8601DateFormatter().string(from: Date()))
        Note: \(message)
        """
        return writeReport(prefix: "diag", content: report)
    }

    public func listReports() -> [CrashLogEntry] {
        let dir = crashDirectory()
        guard let urls = try? FileManager.default.contentsOfDirectory(
            at: dir,
            includingPropertiesForKeys: [.contentModificationDateKey, .fileSizeKey],
            options: [.skipsHiddenFiles]
        ) else {
            return []
        }
        return urls
            .filter { $0.pathExtension == "log" }
            .compactMap { url -> CrashLogEntry? in
                let attrs = try? url.resourceValues(forKeys: [.contentModificationDateKey, .fileSizeKey])
                return CrashLogEntry(
                    id: url.lastPathComponent,
                    fileURL: url,
                    fileName: url.lastPathComponent,
                    modifiedAt: attrs?.contentModificationDate ?? Date.distantPast,
                    sizeBytes: attrs?.fileSize ?? 0
                )
            }
            .sorted { $0.modifiedAt > $1.modifiedAt }
    }

    public func readReport(_ entry: CrashLogEntry) -> String {
        (try? String(contentsOf: entry.fileURL, encoding: .utf8)) ?? "无法读取日志文件"
    }

    public func clearAllReports() {
        for entry in listReports() {
            try? FileManager.default.removeItem(at: entry.fileURL)
        }
    }

    private func pruneOldReports(maxKeep: Int) {
        let all = listReports()
        guard all.count > maxKeep else { return }
        for old in all.dropFirst(maxKeep) {
            try? FileManager.default.removeItem(at: old.fileURL)
        }
    }

    fileprivate static func signalDirCString() -> UnsafePointer<CChar>? {
        UnsafePointer(crashDirectoryPathCString)
    }
}

private func aviQoPosixSignalHandler(_ sig: Int32) {
    if let dirPtr = LocalCrashLogger.signalDirCString() {
        var pathBuf = [CChar](repeating: 0, count: 512)
        let dirStr = String(cString: dirPtr)
        let filePath = "\(dirStr)/aviqo_ios_signal_\(sig).log"
        filePath.withCString { cPath in
            strncpy(&pathBuf, cPath, pathBuf.count - 1)
        }
        let fd = open(&pathBuf, O_CREAT | O_WRONLY | O_TRUNC, 0o600)
        if fd >= 0 {
            let msg = "Aviqo iOS Fatal POSIX Signal: \(sig) (local only, never uploaded)\n"
            _ = msg.withCString { write(fd, $0, strlen($0)) }
            close(fd)
        }
    }
    signal(sig, SIG_DFL)
    raise(sig)
}
