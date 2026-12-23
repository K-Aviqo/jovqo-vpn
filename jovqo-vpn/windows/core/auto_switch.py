"""节点自动切换策略引擎（延迟高或超时自动切至最快健康节点，带防抖与冷却机制）。

安全与审计要点：
- 默认关闭（需用户主动开启），避免在未授权情况下周期性测速。
- 使用连续异常计数（hysteresis）+ 最小收益差值（min_gain_ms）+ 冷却期（cooldown_sec），
  彻底防止节点来回抖动切换。
"""

from __future__ import annotations

from dataclasses import dataclass
import time

from core.models import LatencyResult, VlessRealityNode


@dataclass(frozen=True)
class SwitchDecision:
    should_switch: bool
    target_node: VlessRealityNode | None = None
    reason: str = ""


class AutoSwitchPolicy:
    """确定性的延迟自动切换决策器（纯内存逻辑，100% 可单测）。"""

    def __init__(
        self,
        threshold_ms: int = 350,
        consecutive_triggers: int = 2,
        min_gain_ms: int = 50,
        cooldown_sec: float = 30.0,
    ) -> None:
        self._threshold_ms = max(50, int(threshold_ms))
        self._consecutive_triggers = max(1, int(consecutive_triggers))
        self._min_gain_ms = max(10, int(min_gain_ms))
        self._cooldown_sec = max(5.0, float(cooldown_sec))
        self._bad_streak = 0
        self._last_switch_at: float | None = None

    def configure(
        self,
        threshold_ms: int,
        consecutive_triggers: int = 2,
        min_gain_ms: int = 50,
    ) -> None:
        self._threshold_ms = max(50, int(threshold_ms))
        self._consecutive_triggers = max(1, int(consecutive_triggers))
        self._min_gain_ms = max(10, int(min_gain_ms))

    def reset(self) -> None:
        self._bad_streak = 0

    @property
    def bad_streak(self) -> int:
        return self._bad_streak

    def evaluate(
        self,
        current_node_id: str,
        nodes: list[VlessRealityNode],
        latencies: dict[str, LatencyResult],
        now: float | None = None,
    ) -> SwitchDecision:
        ts = time.monotonic() if now is None else now
        cur_res = latencies.get(current_node_id)

        # 判断当前节点是否健康
        current_healthy = (
            cur_res is not None
            and cur_res.ok
            and cur_res.latency_ms is not None
            and cur_res.latency_ms <= self._threshold_ms
        )
        if current_healthy:
            self._bad_streak = 0
            return SwitchDecision(should_switch=False, reason="当前节点延迟正常")

        self._bad_streak += 1
        if self._bad_streak < self._consecutive_triggers:
            cur_desc = f"{cur_res.latency_ms} ms" if (cur_res and cur_res.ok and cur_res.latency_ms) else "超时/失败"
            return SwitchDecision(
                should_switch=False,
                reason=f"当前节点偏慢（{cur_desc}），防抖计数 {self._bad_streak}/{self._consecutive_triggers}",
            )

        if self._last_switch_at is not None and (ts - self._last_switch_at) < self._cooldown_sec:
            return SwitchDecision(should_switch=False, reason="处于切换冷却期内，暂不切换")

        # 从非占位符备选节点中挑选最快且明显优于当前节点的候选
        best_node: VlessRealityNode | None = None
        best_ms: int | None = None
        for node in nodes:
            if node.id == current_node_id or node.is_placeholder():
                continue
            r = latencies.get(node.id)
            if r is None or not r.ok or r.latency_ms is None:
                continue
            if r.latency_ms > self._threshold_ms:
                continue
            if best_ms is None or r.latency_ms < best_ms:
                best_ms = r.latency_ms
                best_node = node

        if best_node is None or best_ms is None:
            return SwitchDecision(should_switch=False, reason="暂无更优健康备选节点")

        # 若当前节点只是略高但未断连，需满足最小改善幅度避免无意义切换
        if cur_res is not None and cur_res.ok and cur_res.latency_ms is not None:
            if (cur_res.latency_ms - best_ms) < self._min_gain_ms:
                return SwitchDecision(should_switch=False, reason="备选节点提速幅度未达到防抖阈值")

        self._bad_streak = 0
        self._last_switch_at = ts
        old_desc = f"{cur_res.latency_ms} ms" if (cur_res and cur_res.ok and cur_res.latency_ms) else "不可达"
        return SwitchDecision(
            should_switch=True,
            target_node=best_node,
            reason=f"当前节点 {old_desc} 超过阈值 {self._threshold_ms} ms，自动切换至「{best_node.name}」({best_ms} ms)",
        )
