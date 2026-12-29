"""局域网共享辅助与本地端口冲突预检（纯标准库，零外网发包）。"""

from __future__ import annotations

import ipaddress
import socket


def detect_lan_ipv4_addresses() -> list[str]:
    """检测本机局域网 IPv4 地址（不向外部发送任何数据包），便于局域网设备配置代理。"""
    found: set[str] = set()

    # 方法 1：UDP connect 到私有网段地址仅查询系统路由表，零发包、零 DNS 阻塞
    for probe_target in ("10.255.255.255", "172.31.255.255", "192.168.255.255"):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect((probe_target, 1))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                found.add(ip)
        except OSError:
            pass
        finally:
            s.close()

    # 方法 2：仅当路由表未取到私网 IP 时才回退主机名解析（防离线/防火墙锁定下 DNS 解析阻塞界面）
    if not found:
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
                ip = str(info[4][0])
                try:
                    addr = ipaddress.IPv4Address(ip)
                    if addr.is_private and not addr.is_loopback:
                        found.add(ip)
                except ValueError:
                    pass
        except OSError:
            pass

    return sorted(found)


def check_port_available(host: str, port: int) -> bool:
    """在启动核心前预检本机端口是否被其他程序占用，避免静默启动失败。"""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((host, int(port)))
        return True
    except OSError:
        return False
    finally:
        s.close()
