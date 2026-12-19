// ProxyURIParser.swift
// Aviqo v4.1 · 作者：K总
// 100% 本地离线解析与序列化 6 大协议链接（含 Xray v25+ VLESS ML-KEM-768 encryption 与 pqv 参数）

import Foundation

public enum ProxyURIError: LocalizedError {
    case invalidFormat(String)

    public var errorDescription: String? {
        switch self {
        case .invalidFormat(let msg): return msg
        }
    }
}

public enum ProxyURIParser {
    private static let schemes = ["vless://", "vmess://", "trojan://", "ss://", "hy2://", "hysteria2://", "tuic://"]

    public static func parse(_ rawURI: String) throws -> ProxyNode {
        let uri = rawURI.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !uri.isEmpty else { throw ProxyURIError.invalidFormat("链接不能为空") }
        let low = uri.lowercased()

        if low.hasPrefix("vless://") { return try parseVLESS(uri) }
        if low.hasPrefix("vmess://") { return try parseVMess(uri) }
        if low.hasPrefix("trojan://") { return try parseTrojan(uri) }
        if low.hasPrefix("ss://") { return try parseShadowsocks(uri) }
        if low.hasPrefix("hy2://") || low.hasPrefix("hysteria2://") { return try parseHysteria2(uri) }
        if low.hasPrefix("tuic://") { return try parseTUIC(uri) }

        throw ProxyURIError.invalidFormat("不支持的协议链接（支持 vless/vmess/trojan/ss/hy2/tuic）")
    }

    public static func parseBatch(_ text: String, subscriptionId: String = "") -> (nodes: [ProxyNode], skipped: Int) {
        var content = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if !schemes.contains(where: { content.lowercased().contains($0) }) {
            if let decoded = base64DecodeString(content), schemes.contains(where: { decoded.lowercased().contains($0) }) {
                content = decoded
            }
        }

        var nodes: [ProxyNode] = []
        var seen = Set<String>()
        var skipped = 0

        for line in content.components(separatedBy: .newlines) {
            let trimmed = line.trimmingCharacters(in: .whitespacesAndNewlines)
            if trimmed.isEmpty || trimmed.hasPrefix("#") { continue }
            do {
                var node = try parse(trimmed)
                node.subscriptionId = subscriptionId
                let dedup = "\(node.protocol.rawValue)|\(node.address.lowercased())|\(node.port)|\(node.uuid)|\(node.password)|\(node.encryption)"
                if !seen.contains(dedup) {
                    seen.insert(dedup)
                    nodes.append(node)
                }
            } catch {
                skipped += 1
            }
        }
        return (nodes, skipped)
    }

    public static func buildURI(_ node: ProxyNode) -> String {
        let host = node.address.contains(":") && !node.address.hasPrefix("[") ? "[\(node.address)]" : node.address
        let frag = node.name.addingPercentEncoding(withAllowedCharacters: .urlFragmentAllowed) ?? node.name

        switch node.protocol {
        case .vless:
            var items: [URLQueryItem] = [
                URLQueryItem(name: "encryption", value: node.encryption.isEmpty ? "none" : node.encryption),
                URLQueryItem(name: "security", value: node.security.isEmpty ? "reality" : node.security),
                URLQueryItem(name: "type", value: node.network.isEmpty ? "tcp" : node.network),
            ]
            if !node.flow.isEmpty { items.append(URLQueryItem(name: "flow", value: node.flow)) }
            if !node.serverName.isEmpty { items.append(URLQueryItem(name: "sni", value: node.serverName)) }
            if !node.fingerprint.isEmpty { items.append(URLQueryItem(name: "fp", value: node.fingerprint)) }
            if node.security == "reality" {
                items.append(URLQueryItem(name: "pbk", value: node.publicKey))
                if !node.shortId.isEmpty { items.append(URLQueryItem(name: "sid", value: node.shortId)) }
                if !node.spiderX.isEmpty { items.append(URLQueryItem(name: "spx", value: node.spiderX)) }
                if !node.pqv.isEmpty { items.append(URLQueryItem(name: "pqv", value: node.pqv)) }
            }
            var comp = URLComponents()
            comp.scheme = "vless"
            comp.user = node.uuid
            comp.host = node.address
            comp.port = node.port
            comp.queryItems = items
            comp.fragment = node.name
            return comp.string ?? "vless://\(node.uuid)@\(host):\(node.port)#\(frag)"

        case .vmess:
            let dict: [String: String] = [
                "v": "2", "ps": node.name, "add": node.address, "port": String(node.port),
                "id": node.uuid, "aid": String(node.alterId), "scy": node.vmessSecurity,
                "net": node.network, "type": "none", "host": node.wsHost, "path": node.wsPath,
                "tls": node.security == "tls" ? "tls" : "", "sni": node.serverName,
            ]
            let data = (try? JSONSerialization.data(withJSONObject: dict)) ?? Data()
            return "vmess://\(data.base64EncodedString())"

        case .trojan:
            let pass = node.password.addingPercentEncoding(withAllowedCharacters: .urlUserAllowed) ?? node.password
            return "trojan://\(pass)@\(host):\(node.port)?security=\(node.security)&type=\(node.network)&sni=\(node.serverName)#\(frag)"

        case .shadowsocks:
            let cred = Data("\(node.method):\(node.password)".utf8).base64EncodedString()
            return "ss://\(cred)@\(host):\(node.port)#\(frag)"

        case .hysteria2:
            let pass = node.password.addingPercentEncoding(withAllowedCharacters: .urlUserAllowed) ?? node.password
            var q = "sni=\(node.serverName)"
            if !node.obfs.isEmpty { q += "&obfs=\(node.obfs)&obfs-password=\(node.obfsPassword)" }
            return "hy2://\(pass)@\(host):\(node.port)?\(q)#\(frag)"

        case .tuic:
            let pass = node.password.addingPercentEncoding(withAllowedCharacters: .urlPasswordAllowed) ?? node.password
            return "tuic://\(node.uuid):\(pass)@\(host):\(node.port)?sni=\(node.serverName)&congestion_control=\(node.congestionControl)&alpn=\(node.alpn.isEmpty ? "h3" : node.alpn)#\(frag)"
        }
    }

    // MARK: - Protocol Specific Parsers

    private static func parseVLESS(_ uri: String) throws -> ProxyNode {
        guard let comp = URLComponents(string: uri),
              let uuid = comp.user, !uuid.isEmpty,
              let host = comp.host, !host.isEmpty,
              let port = comp.port else {
            throw ProxyURIError.invalidFormat("VLESS 链接缺少 UUID、主机或端口")
        }
        let q = queryMap(comp)
        let node = ProxyNode(
            name: (comp.fragment?.removingPercentEncoding ?? "").isEmpty ? "\(host):\(port)" : (comp.fragment?.removingPercentEncoding ?? "\(host):\(port)"),
            protocol: .vless,
            address: host,
            port: port,
            uuid: uuid,
            flow: q["flow"] ?? "xtls-rprx-vision",
            encryption: q["encryption"] ?? "none",  // 支持标准 "none" 与后量子 "mlkem768x256plus.*"
            pqv: q["pqv"] ?? "",
            network: (q["type"] ?? "tcp").lowercased(),
            security: (q["security"] ?? "reality").lowercased(),
            serverName: q["sni"] ?? "",
            fingerprint: (q["fp"] ?? "chrome").lowercased(),
            publicKey: q["pbk"] ?? "",
            shortId: q["sid"] ?? "",
            spiderX: q["spx"] ?? "/",
            alpn: q["alpn"] ?? "",
            wsPath: q["path"] ?? "/",
            wsHost: q["host"] ?? "",
            grpcServiceName: q["serviceName"] ?? ""
        )
        let errs = node.validate()
        if !errs.isEmpty { throw ProxyURIError.invalidFormat(errs.joined(separator: "；")) }
        return node
    }

    private static func parseVMess(_ uri: String) throws -> ProxyNode {
        let payload = String(uri.dropFirst("vmess://".count))
        guard let decoded = base64DecodeString(payload),
              let data = decoded.data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            throw ProxyURIError.invalidFormat("VMess Base64/JSON 解析失败")
        }
        let host = String(describing: obj["add"] ?? "")
        let port = Int(String(describing: obj["port"] ?? "0")) ?? 0
        let uuid = String(describing: obj["id"] ?? "")
        let name = String(describing: obj["ps"] ?? "\(host):\(port)")
        let node = ProxyNode(
            name: name,
            protocol: .vmess,
            address: host,
            port: port,
            uuid: uuid,
            alterId: Int(String(describing: obj["aid"] ?? "0")) ?? 0,
            vmessSecurity: String(describing: obj["scy"] ?? "auto"),
            flow: "",
            encryption: "none",
            network: String(describing: obj["net"] ?? "tcp").lowercased(),
            security: String(describing: obj["tls"] ?? "none").lowercased().isEmpty ? "none" : String(describing: obj["tls"] ?? "none").lowercased(),
            serverName: String(describing: obj["sni"] ?? obj["host"] ?? ""),
            publicKey: "",
            shortId: "",
            wsPath: String(describing: obj["path"] ?? "/"),
            wsHost: String(describing: obj["host"] ?? "")
        )
        let errs = node.validate()
        if !errs.isEmpty { throw ProxyURIError.invalidFormat(errs.joined(separator: "；")) }
        return node
    }

    private static func parseTrojan(_ uri: String) throws -> ProxyNode {
        guard let comp = URLComponents(string: uri),
              let password = comp.user, !password.isEmpty,
              let host = comp.host, !host.isEmpty,
              let port = comp.port else {
            throw ProxyURIError.invalidFormat("Trojan 链接缺少密码、主机或端口")
        }
        let q = queryMap(comp)
        let node = ProxyNode(
            name: comp.fragment?.removingPercentEncoding ?? "\(host):\(port)",
            protocol: .trojan,
            address: host,
            port: port,
            uuid: "",
            password: password,
            flow: "",
            network: (q["type"] ?? "tcp").lowercased(),
            security: (q["security"] ?? "tls").lowercased(),
            serverName: q["sni"] ?? host,
            fingerprint: q["fp"] ?? "chrome",
            publicKey: "",
            shortId: "",
            allowInsecure: q["allowInsecure"] == "1"
        )
        let errs = node.validate()
        if !errs.isEmpty { throw ProxyURIError.invalidFormat(errs.joined(separator: "；")) }
        return node
    }

    private static func parseShadowsocks(_ uri: String) throws -> ProxyNode {
        var body = String(uri.dropFirst("ss://".count))
        var remark = ""
        if let hash = body.firstIndex(of: "#") {
            remark = String(body[body.index(after: hash)...]).removingPercentEncoding ?? ""
            body = String(body[..<hash])
        }
        if let qIdx = body.firstIndex(of: "?") {
            body = String(body[..<qIdx])
        }
        let userInfo: String
        let hostPort: String
        if let at = body.lastIndex(of: "@") {
            let rawUser = String(body[..<at])
            userInfo = rawUser.contains(":") ? rawUser : (base64DecodeString(rawUser) ?? rawUser)
            hostPort = String(body[body.index(after: at)...])
        } else if let decoded = base64DecodeString(body), let at = decoded.lastIndex(of: "@") {
            userInfo = String(decoded[..<at])
            hostPort = String(decoded[decoded.index(after: at)...])
        } else {
            throw ProxyURIError.invalidFormat("Shadowsocks 链接格式无效")
        }
        guard let colon = userInfo.firstIndex(of: ":"),
              let hp = URLComponents(string: "ss://\(hostPort)"),
              let host = hp.host, let port = hp.port else {
            throw ProxyURIError.invalidFormat("Shadowsocks 缺少加密方式、密码或端口")
        }
        let method = String(userInfo[..<colon])
        let pass = String(userInfo[userInfo.index(after: colon)...])
        return ProxyNode(
            name: remark.isEmpty ? "\(host):\(port)" : remark,
            protocol: .shadowsocks,
            address: host,
            port: port,
            uuid: "",
            password: pass,
            method: method,
            flow: "",
            network: "tcp",
            security: "none",
            serverName: "",
            publicKey: "",
            shortId: ""
        )
    }

    private static func parseHysteria2(_ uri: String) throws -> ProxyNode {
        let normalized = "hysteria2://" + (uri.components(separatedBy: "://").dropFirst().joined(separator: "://"))
        guard let comp = URLComponents(string: normalized),
              let password = comp.user, !password.isEmpty,
              let host = comp.host, !host.isEmpty else {
            throw ProxyURIError.invalidFormat("Hysteria2 链接缺少密码或服务器地址")
        }
        let q = queryMap(comp)
        return ProxyNode(
            name: comp.fragment?.removingPercentEncoding ?? "\(host):\(comp.port ?? 443)",
            protocol: .hysteria2,
            address: host,
            port: comp.port ?? 443,
            uuid: "",
            password: password,
            flow: "",
            network: "udp",
            security: "tls",
            serverName: q["sni"] ?? host,
            publicKey: "",
            shortId: "",
            allowInsecure: q["insecure"] == "1",
            obfs: q["obfs"] ?? "",
            obfsPassword: q["obfs-password"] ?? ""
        )
    }

    private static func parseTUIC(_ uri: String) throws -> ProxyNode {
        guard let comp = URLComponents(string: uri),
              let uuid = comp.user, !uuid.isEmpty,
              let password = comp.password, !password.isEmpty,
              let host = comp.host, !host.isEmpty else {
            throw ProxyURIError.invalidFormat("TUIC 链接缺少 UUID、密码或服务器地址")
        }
        let q = queryMap(comp)
        let node = ProxyNode(
            name: comp.fragment?.removingPercentEncoding ?? "\(host):\(comp.port ?? 443)",
            protocol: .tuic,
            address: host,
            port: comp.port ?? 443,
            uuid: uuid,
            password: password,
            flow: "",
            network: "udp",
            security: "tls",
            serverName: q["sni"] ?? host,
            publicKey: "",
            shortId: "",
            alpn: q["alpn"] ?? "h3",
            allowInsecure: q["allow_insecure"] == "1",
            congestionControl: q["congestion_control"] ?? "bbr",
            udpRelayMode: q["udp_relay_mode"] ?? "native"
        )
        let errs = node.validate()
        if !errs.isEmpty { throw ProxyURIError.invalidFormat(errs.joined(separator: "；")) }
        return node
    }

    private static func queryMap(_ comp: URLComponents) -> [String: String] {
        var map: [String: String] = [:]
        for item in comp.queryItems ?? [] {
            map[item.name] = item.value ?? ""
        }
        return map
    }

    private static func base64DecodeString(_ raw: String) -> String? {
        var s = raw.replacingOccurrences(of: "-", with: "+")
            .replacingOccurrences(of: "_", with: "/")
            .components(separatedBy: .whitespacesAndNewlines).joined()
        let rem = s.count % 4
        if rem > 0 { s += String(repeating: "=", count: 4 - rem) }
        guard let data = Data(base64Encoded: s) else { return nil }
        return String(data: data, encoding: .utf8)
    }
}
