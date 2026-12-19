// ProxyURIParser.swift
// Aviqo v4.1 for iOS — Author: K总
// 100% offline parser & serializer for VLESS (including ML-KEM-768 `encryption` & `pqv`),
// VMess, Trojan, Shadowsocks, Hysteria2, and TUIC v5 share URIs.

import Foundation

public enum ProxyURIError: LocalizedError {
    case unsupportedScheme(String)
    case malformedURI(String)
    case invalidBase64

    public var errorDescription: String? {
        switch self {
        case .unsupportedScheme(let s): return "不支持的协议前缀: \(s)"
        case .malformedURI(let m): return "节点链接格式无效: \(m)"
        case .invalidBase64: return "Base64 内容解码失败"
        }
    }
}

public enum ProxyURIParser {
    private static let supportedPrefixes = [
        "vless://", "vmess://", "trojan://", "ss://", "hysteria2://", "hy2://", "tuic://"
    ]

    /// Parses one or many share URIs (plain text lines or Base64-encoded subscription text) completely offline.
    public static func parseBatch(_ rawText: String) -> (nodes: [ProxyNode], errors: [String]) {
        let trimmed = rawText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return ([], []) }

        var candidateText = trimmed
        let lowered = trimmed.lowercased()
        let containsKnownScheme = supportedPrefixes.contains { lowered.contains($0) }
        if !containsKnownScheme, let decoded = decodeBase64Flexible(trimmed) {
            candidateText = decoded
        }

        var nodes: [ProxyNode] = []
        var errors: [String] = []
        let lines = candidateText.components(separatedBy: .newlines)
        for line in lines {
            let item = line.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !item.isEmpty else { continue }
            do {
                let node = try parseSingle(item)
                nodes.append(node)
            } catch {
                errors.append(error.localizedDescription)
            }
        }
        return (nodes, errors)
    }

    public static func parseSingle(_ uri: String) throws -> ProxyNode {
        let clean = uri.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let schemeRange = clean.range(of: "://") else {
            throw ProxyURIError.malformedURI("缺少协议头")
        }
        let scheme = String(clean[..<schemeRange.lowerBound]).lowercased()
        switch scheme {
        case "vless":
            return try parseVLESS(clean)
        case "vmess":
            return try parseVMess(clean)
        case "trojan":
            return try parseTrojan(clean)
        case "ss":
            return try parseShadowsocks(clean)
        case "hysteria2", "hy2":
            return try parseHysteria2(clean)
        case "tuic":
            return try parseTUIC(clean)
        default:
            throw ProxyURIError.unsupportedScheme(scheme)
        }
    }

    private static func parseVLESS(_ uri: String) throws -> ProxyNode {
        guard let comps = URLComponents(string: uri),
              let host = comps.host, !host.isEmpty else {
            throw ProxyURIError.malformedURI("VLESS 地址解析失败")
        }
        let query = queryDict(comps)
        let name = comps.fragment?.removingPercentEncoding ?? "VLESS-\(host)"
        let encryption = query["encryption"] ?? "none"
        let pqv = query["pqv"] ?? query["mldsa65verify"] ?? ""

        return ProxyNode(
            name: name.isEmpty ? "VLESS-\(host)" : name,
            proto: .vless,
            server: host,
            port: comps.port ?? 443,
            uuid: comps.user ?? "",
            flow: query["flow"] ?? "",
            vlessEncryption: encryption.isEmpty ? "none" : encryption,
            pqv: pqv,
            security: query["security"] ?? "none",
            sni: query["sni"] ?? host,
            fingerprint: query["fp"] ?? "chrome",
            publicKey: query["pbk"] ?? "",
            shortId: query["sid"] ?? "",
            spiderX: query["spx"] ?? "/",
            network: query["type"] ?? "tcp",
            path: query["path"] ?? "",
            host: query["host"] ?? "",
            serviceName: query["serviceName"] ?? "",
            alpn: splitCSV(query["alpn"]),
            insecure: query["allowInsecure"] == "1" || query["insecure"] == "1"
        )
    }

    private static func parseVMess(_ uri: String) throws -> ProxyNode {
        let payload = String(uri.dropFirst("vmess://".count))
        guard let decoded = decodeBase64Flexible(payload),
              let data = decoded.data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            throw ProxyURIError.invalidBase64
        }
        let server = (obj["add"] as? String) ?? ""
        guard !server.isEmpty else {
            throw ProxyURIError.malformedURI("VMess 缺少 add 字段")
        }
        let port: Int
        if let pInt = obj["port"] as? Int {
            port = pInt
        } else if let pStr = obj["port"] as? String, let parsed = Int(pStr) {
            port = parsed
        } else {
            port = 443
        }
        let name = (obj["ps"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? "VMess-\(server)"
        return ProxyNode(
            name: name.isEmpty ? "VMess-\(server)" : name,
            proto: .vmess,
            server: server,
            port: port,
            uuid: (obj["id"] as? String) ?? "",
            method: (obj["scy"] as? String) ?? "auto",
            flow: "",
            vlessEncryption: "none",
            security: ((obj["tls"] as? String) ?? "").lowercased() == "tls" ? "tls" : "none",
            sni: (obj["sni"] as? String) ?? (obj["host"] as? String) ?? server,
            fingerprint: (obj["fp"] as? String) ?? "chrome",
            network: (obj["net"] as? String) ?? "tcp",
            path: (obj["path"] as? String) ?? "",
            host: (obj["host"] as? String) ?? "",
            alpn: splitCSV(obj["alpn"] as? String)
        )
    }

    private static func parseTrojan(_ uri: String) throws -> ProxyNode {
        guard let comps = URLComponents(string: uri),
              let host = comps.host, !host.isEmpty else {
            throw ProxyURIError.malformedURI("Trojan 地址解析失败")
        }
        let query = queryDict(comps)
        let name = comps.fragment?.removingPercentEncoding ?? "Trojan-\(host)"
        return ProxyNode(
            name: name.isEmpty ? "Trojan-\(host)" : name,
            proto: .trojan,
            server: host,
            port: comps.port ?? 443,
            password: comps.user ?? "",
            flow: "",
            vlessEncryption: "none",
            security: query["security"] ?? "tls",
            sni: query["sni"] ?? host,
            fingerprint: query["fp"] ?? "chrome",
            network: query["type"] ?? "tcp",
            path: query["path"] ?? "",
            host: query["host"] ?? "",
            serviceName: query["serviceName"] ?? "",
            alpn: splitCSV(query["alpn"]),
            insecure: query["allowInsecure"] == "1" || query["insecure"] == "1"
        )
    }

    private static func parseShadowsocks(_ uri: String) throws -> ProxyNode {
        let withoutScheme = String(uri.dropFirst("ss://".count))
        let parts = withoutScheme.split(separator: "#", maxSplits: 1).map(String.init)
        let body = parts[0]
        let fragment = parts.count > 1 ? (parts[1].removingPercentEncoding ?? parts[1]) : ""

        var method = "aes-256-gcm"
        var password = ""
        var host = ""
        var port = 8388

        if body.contains("@") {
            let atParts = body.split(separator: "@", maxSplits: 1).map(String.init)
            let userInfoRaw = atParts[0]
            let hostPort = atParts[1].split(separator: "?", maxSplits: 1).map(String.init)[0]
            let decodedUserInfo = userInfoRaw.contains(":") ? userInfoRaw : (decodeBase64Flexible(userInfoRaw) ?? userInfoRaw)
            let cred = decodedUserInfo.split(separator: ":", maxSplits: 1).map(String.init)
            if cred.count == 2 {
                method = cred[0]
                password = cred[1]
            }
            (host, port) = try splitHostPort(hostPort)
        } else {
            guard let decoded = decodeBase64Flexible(body) else {
                throw ProxyURIError.invalidBase64
            }
            let atParts = decoded.split(separator: "@", maxSplits: 1).map(String.init)
            guard atParts.count == 2 else {
                throw ProxyURIError.malformedURI("Shadowsocks Base64 内容缺少 @")
            }
            let cred = atParts[0].split(separator: ":", maxSplits: 1).map(String.init)
            guard cred.count == 2 else {
                throw ProxyURIError.malformedURI("Shadowsocks 缺少加密方式或密码")
            }
            method = cred[0]
            password = cred[1]
            (host, port) = try splitHostPort(atParts[1])
        }

        return ProxyNode(
            name: fragment.isEmpty ? "SS-\(host)" : fragment,
            proto: .shadowsocks,
            server: host,
            port: port,
            password: password,
            method: method,
            flow: "",
            vlessEncryption: "none",
            security: "none"
        )
    }

    private static func parseHysteria2(_ uri: String) throws -> ProxyNode {
        let normalized = uri.lowercased().hasPrefix("hy2://")
            ? "hysteria2://" + uri.dropFirst("hy2://".count)
            : uri
        guard let comps = URLComponents(string: normalized),
              let host = comps.host, !host.isEmpty else {
            throw ProxyURIError.malformedURI("Hysteria2 地址解析失败")
        }
        let query = queryDict(comps)
        let name = comps.fragment?.removingPercentEncoding ?? "Hy2-\(host)"
        return ProxyNode(
            name: name.isEmpty ? "Hy2-\(host)" : name,
            proto: .hysteria2,
            server: host,
            port: comps.port ?? 443,
            password: comps.user ?? "",
            flow: "",
            vlessEncryption: "none",
            security: "tls",
            sni: query["sni"] ?? host,
            alpn: splitCSV(query["alpn"]),
            insecure: query["insecure"] == "1" || query["allowInsecure"] == "1",
            obfs: query["obfs"] ?? "",
            obfsPassword: query["obfs-password"] ?? "",
            upMbps: Int(query["upmbps"] ?? "") ?? 50,
            downMbps: Int(query["downmbps"] ?? "") ?? 200
        )
    }

    private static func parseTUIC(_ uri: String) throws -> ProxyNode {
        guard let comps = URLComponents(string: uri),
              let host = comps.host, !host.isEmpty else {
            throw ProxyURIError.malformedURI("TUIC 地址解析失败")
        }
        let query = queryDict(comps)
        let name = comps.fragment?.removingPercentEncoding ?? "TUIC-\(host)"
        return ProxyNode(
            name: name.isEmpty ? "TUIC-\(host)" : name,
            proto: .tuic,
            server: host,
            port: comps.port ?? 443,
            uuid: comps.user ?? "",
            password: comps.password ?? "",
            flow: "",
            vlessEncryption: "none",
            security: "tls",
            sni: query["sni"] ?? host,
            alpn: splitCSV(query["alpn"] ?? "h3"),
            insecure: query["allow_insecure"] == "1" || query["insecure"] == "1",
            congestionControl: query["congestion_control"] ?? "bbr",
            udpRelayMode: query["udp_relay_mode"] ?? "native"
        )
    }

    /// Exports a ProxyNode back into a standard share URI suitable for offline QR generation.
    public static func toShareURI(_ node: ProxyNode) -> String {
        switch node.proto {
        case .vless:
            var comps = URLComponents()
            comps.scheme = "vless"
            comps.user = node.uuid
            comps.host = node.server
            comps.port = node.port
            var items: [URLQueryItem] = [
                URLQueryItem(name: "encryption", value: node.vlessEncryption.isEmpty ? "none" : node.vlessEncryption),
                URLQueryItem(name: "security", value: node.security),
                URLQueryItem(name: "type", value: node.network)
            ]
            if !node.flow.isEmpty { items.append(URLQueryItem(name: "flow", value: node.flow)) }
            if !node.sni.isEmpty { items.append(URLQueryItem(name: "sni", value: node.sni)) }
            if !node.fingerprint.isEmpty { items.append(URLQueryItem(name: "fp", value: node.fingerprint)) }
            if !node.publicKey.isEmpty { items.append(URLQueryItem(name: "pbk", value: node.publicKey)) }
            if !node.shortId.isEmpty { items.append(URLQueryItem(name: "sid", value: node.shortId)) }
            if !node.spiderX.isEmpty { items.append(URLQueryItem(name: "spx", value: node.spiderX)) }
            if !node.pqv.isEmpty { items.append(URLQueryItem(name: "pqv", value: node.pqv)) }
            if !node.path.isEmpty { items.append(URLQueryItem(name: "path", value: node.path)) }
            if !node.host.isEmpty { items.append(URLQueryItem(name: "host", value: node.host)) }
            comps.queryItems = items
            comps.fragment = node.name
            return comps.string ?? ""

        case .vmess:
            let payload: [String: Any] = [
                "v": "2",
                "ps": node.name,
                "add": node.server,
                "port": String(node.port),
                "id": node.uuid,
                "aid": "0",
                "scy": node.method.isEmpty ? "auto" : node.method,
                "net": node.network,
                "type": "none",
                "host": node.host,
                "path": node.path,
                "tls": node.security == "tls" ? "tls" : "",
                "sni": node.sni
            ]
            let data = (try? JSONSerialization.data(withJSONObject: payload)) ?? Data()
            return "vmess://" + data.base64EncodedString()

        case .trojan:
            var comps = URLComponents()
            comps.scheme = "trojan"
            comps.user = node.password
            comps.host = node.server
            comps.port = node.port
            comps.queryItems = [
                URLQueryItem(name: "security", value: node.security),
                URLQueryItem(name: "sni", value: node.sni),
                URLQueryItem(name: "type", value: node.network)
            ]
            comps.fragment = node.name
            return comps.string ?? ""

        case .shadowsocks:
            let userInfo = Data("\(node.method):\(node.password)".utf8).base64EncodedString()
            let frag = node.name.addingPercentEncoding(withAllowedCharacters: .urlFragmentAllowed) ?? node.name
            return "ss://\(userInfo)@\(node.server):\(node.port)#\(frag)"

        case .hysteria2:
            var comps = URLComponents()
            comps.scheme = "hysteria2"
            comps.user = node.password
            comps.host = node.server
            comps.port = node.port
            var items = [URLQueryItem(name: "sni", value: node.sni)]
            if !node.obfs.isEmpty {
                items.append(URLQueryItem(name: "obfs", value: node.obfs))
                items.append(URLQueryItem(name: "obfs-password", value: node.obfsPassword))
            }
            if node.insecure {
                items.append(URLQueryItem(name: "insecure", value: "1"))
            }
            comps.queryItems = items
            comps.fragment = node.name
            return comps.string ?? ""

        case .tuic:
            var comps = URLComponents()
            comps.scheme = "tuic"
            comps.user = node.uuid
            comps.password = node.password
            comps.host = node.server
            comps.port = node.port
            comps.queryItems = [
                URLQueryItem(name: "sni", value: node.sni),
                URLQueryItem(name: "congestion_control", value: node.congestionControl),
                URLQueryItem(name: "udp_relay_mode", value: node.udpRelayMode),
                URLQueryItem(name: "alpn", value: node.alpn.joined(separator: ","))
            ]
            comps.fragment = node.name
            return comps.string ?? ""
        }
    }

    private static func queryDict(_ comps: URLComponents) -> [String: String] {
        var result: [String: String] = [:]
        for item in comps.queryItems ?? [] {
            result[item.name] = item.value ?? ""
        }
        return result
    }

    private static func splitCSV(_ raw: String?) -> [String] {
        guard let raw, !raw.isEmpty else { return [] }
        return raw.split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
    }

    private static func splitHostPort(_ hostPort: String) throws -> (String, Int) {
        if hostPort.hasPrefix("["), let closeIdx = hostPort.firstIndex(of: "]") {
            let host = String(hostPort[hostPort.index(after: hostPort.startIndex)..<closeIdx])
            let remainder = hostPort[hostPort.index(after: closeIdx)...]
            if remainder.hasPrefix(":"), let port = Int(remainder.dropFirst()) {
                return (host, port)
            }
            return (host, 443)
        }
        guard let colonIdx = hostPort.lastIndex(of: ":") else {
            throw ProxyURIError.malformedURI("缺少端口号: \(hostPort)")
        }
        let host = String(hostPort[..<colonIdx])
        guard let port = Int(hostPort[hostPort.index(after: colonIdx)...]) else {
            throw ProxyURIError.malformedURI("端口号无效")
        }
        return (host, port)
    }

    private static func decodeBase64Flexible(_ raw: String) -> String? {
        var normalized = raw
            .replacingOccurrences(of: "-", with: "+")
            .replacingOccurrences(of: "_", with: "/")
            .replacingOccurrences(of: "\n", with: "")
            .replacingOccurrences(of: "\r", with: "")
            .trimmingCharacters(in: .whitespacesAndNewlines)
        let rem = normalized.count % 4
        if rem > 0 {
            normalized += String(repeating: "=", count: 4 - rem)
        }
        guard let data = Data(base64Encoded: normalized) else { return nil }
        return String(data: data, encoding: .utf8)
    }
}
