"""节点延迟测试与批量测速排序模块（仅由用户手动点击或主动开启自动切换时触发）。"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import http.client
import socket
import ssl
import time
from urllib.parse import urlparse

from core.models import LatencyResult, VlessRealityNode


def measure_tcp_latency(node: VlessRealityNode, timeout: float = 3.0) -> LatencyResult:
    if node.is_placeholder():
        return LatencyResult(
            node_id=node.id,
            ok=False,
            latency_ms=None,
            method="TCP",
            error="节点仍为占位符，请先填写真实服务器信息",
        )

    host = node.address.strip()
    port = int(node.port)
    start = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            elapsed_ms = max(1, int(round((time.perf_counter() - start) * 1000)))
            return LatencyResult(node_id=node.id, ok=True, latency_ms=elapsed_ms, method="TCP")
    except socket.timeout:
        return LatencyResult(node_id=node.id, ok=False, latency_ms=None, method="TCP", error="连接超时")
    except OSError as exc:
        return LatencyResult(node_id=node.id, ok=False, latency_ms=None, method="TCP", error=str(exc))


def measure_proxy_http_latency(
    node_id: str,
    proxy_host: str,
    proxy_port: int,
    test_url: str = "http://www.gstatic.com/generate_204",
    timeout: float = 5.0,
) -> LatencyResult:
    parsed = urlparse(test_url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return LatencyResult(node_id=node_id, ok=False, latency_ms=None, method="HTTP", error="测速 URL 格式无效")

    target_host = parsed.hostname
    target_port = parsed.port or (443 if parsed.scheme == "https" else 80)
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"

    start = time.perf_counter()
    conn: http.client.HTTPConnection | None = None
    try:
        if parsed.scheme == "https":
            ctx = ssl.create_default_context()
            conn = http.client.HTTPSConnection(proxy_host, proxy_port, timeout=timeout, context=ctx)
            conn.set_tunnel(target_host, target_port)
            conn.request("GET", path, headers={"Host": target_host, "Connection": "close"})
        else:
            conn = http.client.HTTPConnection(proxy_host, proxy_port, timeout=timeout)
            full_url = f"http://{target_host}:{target_port}{path}"
            conn.request("GET", full_url, headers={"Host": target_host, "Connection": "close"})

        resp = conn.getresponse()
        resp.read()
        elapsed_ms = max(1, int(round((time.perf_counter() - start) * 1000)))
        if 200 <= resp.status < 400:
            return LatencyResult(node_id=node_id, ok=True, latency_ms=elapsed_ms, method="HTTP")
        return LatencyResult(node_id=node_id, ok=False, latency_ms=elapsed_ms, method="HTTP", error=f"HTTP {resp.status}")
    except Exception as exc:
        return LatencyResult(node_id=node_id, ok=False, latency_ms=None, method="HTTP", error=str(exc))
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def measure_nodes_tcp_batch(
    nodes: list[VlessRealityNode],
    timeout: float = 3.0,
    max_workers: int = 8,
    on_each=None,
) -> list[LatencyResult]:
    if not nodes:
        return []
    results: list[LatencyResult] = []
    workers = min(max_workers, max(1, len(nodes)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        future_map = {pool.submit(measure_tcp_latency, node, timeout): node for node in nodes}
        for future in as_completed(future_map):
            res = future.result()
            results.append(res)
            if on_each is not None:
                try:
                    on_each(res)
                except Exception:
                    pass
    return results


def sort_nodes_by_latency(
    nodes: list[VlessRealityNode],
    latencies: dict[str, LatencyResult],
) -> list[VlessRealityNode]:
    def sort_key(item: tuple[int, VlessRealityNode]) -> tuple[int, int, int]:
        orig_idx, node = item
        res = latencies.get(node.id)
        if res is not None and res.ok and res.latency_ms is not None:
            return (0, res.latency_ms, orig_idx)
        if res is None:
            return (1, 999999, orig_idx)
        return (2, 999999, orig_idx)

    indexed = list(enumerate(nodes))
    indexed.sort(key=sort_key)
    return [node for _, node in indexed]


def find_fastest_node(
    nodes: list[VlessRealityNode],
    latencies: dict[str, LatencyResult],
) -> VlessRealityNode | None:
    for node in sort_nodes_by_latency(nodes, latencies):
        if node.is_placeholder():
            continue
        res = latencies.get(node.id)
        if res is not None and res.ok and res.latency_ms is not None:
            return node
    return None


def wait_local_port(port: int, timeout_sec: float = 5.0, is_alive=None) -> bool:
    """等本地代理端口可连（核心真起来且端口已监听才算已连接），超时返回 False。"""
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        if is_alive is not None and not is_alive():
            return False
        try:
            with socket.create_connection(("127.0.0.1", int(port)), timeout=0.3):
                return True
        except OSError:
            time.sleep(0.08)
    return False

