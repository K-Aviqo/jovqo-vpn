// CrashLogger.swift
// Aviqo v4.1 · 作者：K总
// 纯本地崩溃日志采集器（捕获未处理异常与 POSIX 致命信号，100% 写本地磁盘，绝不上报任何外部服务器）

import Foundation

public struct CrashLogFile: Identifiable {
    public let id: String
    public let url: URL
    public let filename: String
    public let createdAt: Date
    public let sizeBytes: Int
}

public final class LocalCrashLogger {
    public static let shared = LocalCrashLogger()
    private static var crashDirectoryPath: String = ""

    public var crashDirectory: URL {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
            ?? FileManager.default.temporaryDirectory
        return base.appendingPathComponent("Aviqo/Logs/crashes", isDirectory: true)
    }

    private init() {}

    /// 安装纯本地崩溃捕获钩子（NSException + POSIX 信号），绝不联网发送。
    public func install() {
        let dir = crashDirectory
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        LocalCrashLogger.crashDirectoryPath = dir.path

        NSSetUncaughtExceptionHandler { exception in
            let report = """
            === Aviqo v\(AviqoMeta.version) 本地崩溃报告（作者：\(AviqoMeta.author)） ===
            时间: \(ISO8601DateFormatter().string(from: Date()))
            类型: NSException (\(exception.name.rawValue))
            原因: \(exception.reason ?? "Unknown")
            隐私声明: 本日志仅保存于本机磁盘，未向任何服务器上传。

            调用栈:
            \(exception.callStackSymbols.joined(separator: "\n"))
            """
            LocalCrashLogger.writeReportSync(report, prefix: "exception")
        }

        let signals: [Int32] = [SIGABRT, SIGSEGV, SIGBUS, SIGILL, SIGFPE, SIGTRAP]
        for sig in signals {
            signal(sig) { caught in
                let report = """
                === Aviqo v\(AviqoMeta.version) 本地信号崩溃报告 ===
                时间: \(ISO8601DateFormatter().string(from: Date()))
                信号编号: \(caught)
                调用栈:
                \(Thread.callStackSymbols.joined(separator: "\n"))
                """
                LocalCrashLogger.writeReportSync(report, prefix: "signal-\(caught)")
                signal(caught, SIG_DFL)
                raise(caught)
            }
        }
    }

    public func recordHandledError(context: String, error: Error) {
        let report = """
        === Aviqo v\(AviqoMeta.version) 异常日志 ===
        时间: \(ISO8601DateFormatter().string(from: Date()))
        模块: \(context)
        错误: \(error.localizedDescription)
        """
        LocalCrashLogger.writeReportSync(report, prefix: "error")
    }

    public func listCrashLogs() -> [CrashLogFile] {
        guard let urls = try? FileManager.default.contentsOfDirectory(
            at: crashDirectory,
            includingPropertiesForKeys: [.creationDateKey, .fileSizeKey],
            options: [.skipsHiddenFiles]
        ) else { return [] }

        return urls
            .filter { $0.pathExtension == "log" }
            .compactMap { url -> CrashLogFile? in
                let vals = try? url.resourceValues(forKeys: [.creationDateKey, .fileSizeKey])
                return CrashLogFile(
                    id: url.lastPathComponent,
                    url: url,
                    filename: url.lastPathComponent,
                    createdAt: vals?.creationDate ?? Date.distantPast,
                    sizeBytes: vals?.fileSize ?? 0
                )
            }
            .sorted { $0.createdAt > $1.createdAt }
    }

    public func readLog(_ file: CrashLogFile) -> String {
        (try? String(contentsOf: file.url, encoding: .utf8)) ?? "无法读取日志内容"
    }

    public func clearAll() {
        for item in listCrashLogs() {
            try? FileManager.default.removeItem(at: item.url)
        }
    }

    private static func writeReportSync(_ content: String, prefix: String) {
        guard !crashDirectoryPath.isEmpty else { return }
        let stamp = Int(Date().timeIntervalSince1970)
        let path = "\(crashDirectoryPath)/aviqo-\(prefix)-\(stamp).log"
        try? content.write(toFile: path, atomically: true, encoding: .utf8)
    }
}
