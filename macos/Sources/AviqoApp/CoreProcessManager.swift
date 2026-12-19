// CoreProcessManager.swift
// Aviqo v4.1 for macOS · 作者：K总
// 管理包内 Aviqo Core 内核进程：定位 bin/aviqo-core、启动、等 socks 端口就绪、
// 失败时回传 stderr 尾部真实错误、断开时终止进程。零联网上报。

import Darwin
import Foundation

enum CoreProcessError: LocalizedError {
    case coreNotFound(String)
    case launchFailed(String)
    case exitedEarly(String)
    case portTimeout(Int, String)

    var errorDescription: String? {
        switch self {
        case .coreNotFound(let name):
            return "未找到内核 bin/\(name)，请确认解压完整（bin 文件夹与 aviqo-macos 同级）"
        case .launchFailed(let msg):
            return "内核启动失败：\(msg)"
        case .exitedEarly(let tail):
            return "内核启动后立即退出：\(tail)"
        case .portTimeout(let port, let tail):
            return "内核 socks 端口 \(port) 超时未就绪：\(tail)"
        }
    }
}

final class CoreProcessManager {
    static let shared = CoreProcessManager()

    private var process: Process?
    private var stderrTail: String = ""
    private var intentionalStop = false
    private let lock = NSLock()

    /// 内核非预期退出时回调（参数为 stderr 尾部），由 ViewModel 设置
    var onUnexpectedExit: ((String) -> Void)?

    var isRunning: Bool {
        process?.isRunning ?? false
    }

    /// 当前 CPU 架构对应的内核文件名
    static var coreFileName: String {
        #if arch(arm64)
        return "aviqo-core-arm64"
        #else
        return "aviqo-core"
        #endif
    }

    /// 在多个候选位置查找内核：工作目录 bin/、工作目录上级 bin/（cd aviqo-macos 时）、
    /// 可执行文件同级 bin/、可执行文件上级及上上级 bin/（swift run 的 .build/debug 场景）
    func locateCore() -> URL? {
        let fm = FileManager.default
        let name = CoreProcessManager.coreFileName
        let fallback = name == "aviqo-core" ? "aviqo-core-arm64" : "aviqo-core"
        var bases: [URL] = []
        bases.append(URL(fileURLWithPath: fm.currentDirectoryPath, isDirectory: true))
        if let exe = Bundle.main.executableURL {
            var dir = exe.deletingLastPathComponent()
            for _ in 0..<5 {
                bases.append(dir)
                dir = dir.deletingLastPathComponent()
            }
        }
        if let argv0 = CommandLine.arguments.first, argv0.contains("/") {
            var dir = URL(fileURLWithPath: argv0).deletingLastPathComponent()
            if !dir.path.hasPrefix("/") {
                dir = URL(fileURLWithPath: fm.currentDirectoryPath, isDirectory: true).appendingPathComponent(dir.path)
            }
            for _ in 0..<5 {
                bases.append(dir)
                dir = dir.deletingLastPathComponent()
            }
        }
        for candidateName in [name, fallback] {
            for base in bases {
                let direct = base.appendingPathComponent("bin/\(candidateName)")
                if fm.isExecutableFile(atPath: direct.path) || fm.fileExists(atPath: direct.path) {
                    return direct
                }
                let parent = base.deletingLastPathComponent().appendingPathComponent("bin/\(candidateName)")
                if fm.isExecutableFile(atPath: parent.path) || fm.fileExists(atPath: parent.path) {
                    return parent
                }
            }
        }
        return nil
    }

    /// 启动内核并等待 socks 端口可连；失败抛错并带 stderr 尾部
    func start(configURL: URL, socksPort: Int) async throws {
        stop()
        guard let coreURL = locateCore() else {
            throw CoreProcessError.coreNotFound(CoreProcessManager.coreFileName)
        }
        // 解压后可执行权限可能丢失，补上
        try? FileManager.default.setAttributes(
            [.posixPermissions: 0o755], ofItemAtPath: coreURL.path)

        let proc = Process()
        proc.executableURL = coreURL
        proc.arguments = ["run", "-config", configURL.path]
        var env = ProcessInfo.processInfo.environment
        // geoip.dat / geosite.dat 与内核同在 bin/ 目录
        env["XRAY_LOCATION_ASSET"] = coreURL.deletingLastPathComponent().path
        proc.environment = env

        let errPipe = Pipe()
        let outPipe = Pipe()
        proc.standardError = errPipe
        proc.standardOutput = outPipe

        lock.lock()
        stderrTail = ""
        intentionalStop = false
        lock.unlock()

        errPipe.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            guard !data.isEmpty, let text = String(data: data, encoding: .utf8) else { return }
            self?.appendStderr(text)
        }
        outPipe.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            guard !data.isEmpty, let text = String(data: data, encoding: .utf8) else { return }
            self?.appendStderr(text)
        }
        proc.terminationHandler = { [weak self] _ in
            guard let self = self else { return }
            self.lock.lock()
            let intentional = self.intentionalStop
            let tail = self.stderrTail
            self.lock.unlock()
            if !intentional {
                self.onUnexpectedExit?(tail)
            }
        }

        do {
            try proc.run()
        } catch {
            throw CoreProcessError.launchFailed(error.localizedDescription)
        }
        process = proc

        // 等 socks 端口就绪，最多约 8 秒
        for _ in 0..<80 {
            if !proc.isRunning {
                // 给 stderr 一点时间刷完
                try? await Task.sleep(nanoseconds: 200_000_000)
                throw CoreProcessError.exitedEarly(tailText())
            }
            if CoreProcessManager.canConnect(port: socksPort) {
                return
            }
            try? await Task.sleep(nanoseconds: 100_000_000)
        }
        let tail = tailText()
        stop()
        throw CoreProcessError.portTimeout(socksPort, tail)
    }

    func stop() {
        guard let proc = process else { return }
        lock.lock()
        intentionalStop = true
        lock.unlock()
        if proc.isRunning {
            proc.terminate()
            // 最多等 2 秒，仍不退则强杀
            let deadline = Date().addingTimeInterval(2)
            while proc.isRunning && Date() < deadline {
                Thread.sleep(forTimeInterval: 0.05)
            }
            if proc.isRunning {
                kill(proc.processIdentifier, SIGKILL)
            }
        }
        process = nil
    }

    /// 通过内核 stats API 查询累计流量（字节），失败返回 nil
    func queryTraffic(apiPort: Int) -> (uplink: Int64, downlink: Int64)? {
        guard isRunning, let coreURL = locateCore() else { return nil }
        let proc = Process()
        proc.executableURL = coreURL
        proc.arguments = ["api", "statsquery", "--server=127.0.0.1:\(apiPort)", "-pattern", ""]
        let pipe = Pipe()
        proc.standardOutput = pipe
        proc.standardError = Pipe()
        guard (try? proc.run()) != nil else { return nil }
        let data = pipe.fileHandleForReading.readDataToEndOfFile()
        proc.waitUntilExit()
        guard let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let stats = obj["stat"] as? [[String: Any]] else { return nil }
        var up: Int64 = 0
        var down: Int64 = 0
        for item in stats {
            guard let name = item["name"] as? String else { continue }
            let value = (item["value"] as? NSNumber)?.int64Value ?? 0
            // 只统计代理出站，避免与入站重复计数
            if name.hasPrefix("outbound>>>proxy") && name.hasSuffix(">>>uplink") {
                up += value
            } else if name.hasPrefix("outbound>>>proxy") && name.hasSuffix(">>>downlink") {
                down += value
            }
        }
        return (up, down)
    }

    private func appendStderr(_ text: String) {
        lock.lock()
        stderrTail += text
        if stderrTail.count > 4000 {
            stderrTail = String(stderrTail.suffix(4000))
        }
        lock.unlock()
    }

    private func tailText() -> String {
        lock.lock()
        let tail = stderrTail
        lock.unlock()
        let lines = tail.components(separatedBy: .newlines)
            .map { $0.trimmingCharacters(in: .whitespaces) }
            .filter { !$0.isEmpty }
        let last = lines.suffix(3).joined(separator: " | ")
        return last.isEmpty ? "（内核无错误输出）" : last
    }

    /// 本地 TCP 端口是否可连
    static func canConnect(port: Int) -> Bool {
        let fd = socket(AF_INET, SOCK_STREAM, 0)
        guard fd >= 0 else { return false }
        defer { close(fd) }
        var addr = sockaddr_in()
        addr.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        addr.sin_family = sa_family_t(AF_INET)
        addr.sin_port = in_port_t(UInt16(port).bigEndian)
        addr.sin_addr.s_addr = inet_addr("127.0.0.1")
        let result = withUnsafePointer(to: &addr) { ptr in
            ptr.withMemoryRebound(to: sockaddr.self, capacity: 1) { sockPtr in
                connect(fd, sockPtr, socklen_t(MemoryLayout<sockaddr_in>.size))
            }
        }
        return result == 0
    }
}
