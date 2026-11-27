"""2C4G Resource Guardrails: concurrency semaphores, deterministic LRU cache, burst & daily quotas."""

from __future__ import annotations

import asyncio
import hashlib
import json
import threading
import time
from collections import OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Callable, Literal

from server.auth import Identity
from server.config import Settings
from server.db import Database, seconds_until_midnight_cn, today_cn

QuotaKind = Literal["light", "heavy"]


class QuotaExceededError(Exception):
    def __init__(self, message: str, *, code: str = "quota_exceeded", tier: str = "guest") -> None:
        super().__init__(message)
        self.code = code
        self.tier = tier


class BurstRateLimitError(Exception):
    pass


class ServerBusyError(Exception):
    pass


class ComputeTimeoutError(Exception):
    pass


@dataclass
class QuotaSnapshot:
    tier: Literal["guest", "user"]
    light_used: int
    light_limit: int
    heavy_used: int
    heavy_limit: int
    reset_in_seconds: int

    @property
    def light_remaining(self) -> int:
        return max(0, self.light_limit - self.light_used)

    @property
    def heavy_remaining(self) -> int:
        return max(0, self.heavy_limit - self.heavy_used)

    def to_dict(self) -> dict[str, Any]:
        return {
            "tier": self.tier,
            "light_used": self.light_used,
            "light_limit": self.light_limit,
            "light_remaining": self.light_remaining,
            "heavy_used": self.heavy_used,
            "heavy_limit": self.heavy_limit,
            "heavy_remaining": self.heavy_remaining,
            "reset_in_seconds": self.reset_in_seconds,
        }


class _TTLLRUCache:
    def __init__(self, maxsize: int = 256, ttl_seconds: int = 1800) -> None:
        self.maxsize = max(1, maxsize)
        self.ttl = max(1, ttl_seconds)
        self._data: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str) -> tuple[bool, Any]:
        now = time.monotonic()
        with self._lock:
            entry = self._data.get(key)
            if entry is None:
                return False, None
            expires_at, val = entry
            if expires_at < now:
                self._data.pop(key, None)
                return False, None
            self._data.move_to_end(key)
            return True, val

    def set(self, key: str, value: Any) -> None:
        now = time.monotonic()
        with self._lock:
            self._data[key] = (now + self.ttl, value)
            self._data.move_to_end(key)
            while len(self._data) > self.maxsize:
                self._data.popitem(last=False)


def build_cache_key(prefix: str, params: dict[str, Any]) -> str:
    raw = json.dumps(params, sort_keys=True, separators=(",", ":")).encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()[:24]
    return f"{prefix}:{digest}"


class ResourceGuard:
    def __init__(self, settings: Settings, db: Database) -> None:
        self.settings = settings
        self.db = db
        self._cache = _TTLLRUCache(
            maxsize=settings.sim_cache_maxsize,
            ttl_seconds=settings.sim_cache_ttl_seconds,
        )
        self._burst_lock = threading.Lock()
        self._burst_windows: dict[str, deque[float]] = {}
        self._executor = ThreadPoolExecutor(
            max_workers=max(2, settings.max_concurrent_light + settings.max_concurrent_heavy),
            thread_name_prefix="stk-worker",
        )
        # Per-event-loop semaphores so multiple asyncio.run() / TestClient calls stay safe
        self._loop_sems: dict[int, dict[str, asyncio.Semaphore]] = {}

    def _get_semaphore(self, kind: QuotaKind) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        lid = id(loop)
        if lid not in self._loop_sems:
            self._loop_sems[lid] = {
                "light": asyncio.Semaphore(self.settings.max_concurrent_light),
                "heavy": asyncio.Semaphore(self.settings.max_concurrent_heavy),
            }
        return self._loop_sems[lid][kind]

    def check_cache(self, cache_key: str | None) -> tuple[bool, Any]:
        if not cache_key:
            return False, None
        return self._cache.get(cache_key)

    def check_burst(self, ip: str) -> None:
        now = time.monotonic()
        cutoff = now - 60.0
        with self._burst_lock:
            dq = self._burst_windows.get(ip)
            if dq is None:
                # Prune stale IPs if dict grows large
                if len(self._burst_windows) > 2000:
                    stale = [k for k, v in self._burst_windows.items() if not v or v[-1] < cutoff]
                    for k in stale:
                        self._burst_windows.pop(k, None)
                dq = deque()
                self._burst_windows[ip] = dq
            while dq and dq[0] < cutoff:
                dq.popleft()
            if len(dq) >= self.settings.ip_burst_per_minute:
                raise BurstRateLimitError("请求过于频繁，请稍候 1 分钟再试")
            dq.append(now)

    def snapshot_quota(self, identity: Identity) -> QuotaSnapshot:
        day = today_cn()
        l_used, h_used = self.db.get_usage(identity.subject_key, day)
        if identity.tier == "user":
            l_lim, h_lim = self.settings.user_daily_light, self.settings.user_daily_heavy
        else:
            l_lim, h_lim = self.settings.guest_daily_light, self.settings.guest_daily_heavy
        return QuotaSnapshot(
            tier=identity.tier,
            light_used=l_used,
            light_limit=l_lim,
            heavy_used=h_used,
            heavy_limit=h_lim,
            reset_in_seconds=seconds_until_midnight_cn(),
        )

    def check_quota(self, identity: Identity, ip: str, kind: QuotaKind) -> QuotaSnapshot:
        snap = self.snapshot_quota(identity)
        if kind == "light" and snap.light_used >= snap.light_limit:
            msg = (
                "今日游客基础检验试用额度已用完，验证邮箱免费登录即可立即解锁 150 次/日额度！"
                if identity.tier == "guest"
                else "今日账户基础检验额度已达上限（150 次/日），将于明日 00:00 (UTC+8) 自动重置。"
            )
            raise QuotaExceededError(msg, tier=identity.tier)
        if kind == "heavy" and snap.heavy_used >= snap.heavy_limit:
            msg = (
                "今日游客重计算（模拟/Bootstrap/高清图）试用额度已用完，验证邮箱免费登录即可解锁 40 次/日高配额与 10,000 次模拟上限！"
                if identity.tier == "guest"
                else "今日账户重计算额度已达上限（40 次/日），将于明日 00:00 (UTC+8) 自动重置。"
            )
            raise QuotaExceededError(msg, tier=identity.tier)

        if identity.tier == "guest":
            day = today_cn()
            ip_l, ip_h = self.db.get_usage(f"ip_guest:{ip}", day)
            if kind == "light" and ip_l >= self.settings.ip_guest_daily_light:
                raise QuotaExceededError(
                    "当前网络出口今日游客基础检验总额度已满，请验证个人邮箱免费登录继续使用。",
                    tier="guest",
                )
            if kind == "heavy" and ip_h >= self.settings.ip_guest_daily_heavy:
                raise QuotaExceededError(
                    "当前网络出口今日游客模拟总额度已满，请验证个人邮箱免费登录继续使用。",
                    tier="guest",
                )
        return snap

    def consume_quota(self, identity: Identity, ip: str, kind: QuotaKind) -> QuotaSnapshot:
        day = today_cn()
        self.db.increment_usage(identity.subject_key, kind, day)
        if identity.tier == "guest":
            self.db.increment_usage(f"ip_guest:{ip}", kind, day)
        return self.snapshot_quota(identity)

    async def run_guarded(
        self,
        kind: QuotaKind,
        fn: Callable[..., Any],
        *args: Any,
        cache_key: str | None = None,
        **kwargs: Any,
    ) -> tuple[Any, bool]:
        """Run CPU work under concurrency semaphore + timeout, returning (result, cache_hit)."""
        hit, cached_val = self.check_cache(cache_key)
        if hit:
            return cached_val, True

        sem = self._get_semaphore(kind)
        wait_timeout = self.settings.heavy_queue_timeout_seconds if kind == "heavy" else 2.0
        try:
            await asyncio.wait_for(sem.acquire(), timeout=wait_timeout)
        except TimeoutError as exc:
            raise ServerBusyError("服务器计算队列正忙（2C4G 资源保护中），请 2~3 秒后重试") from exc

        loop = asyncio.get_running_loop()
        try:
            # Double-check deterministic cache after acquiring semaphore to collapse thundering herd
            hit_after, cached_after = self.check_cache(cache_key)
            if hit_after:
                return cached_after, True

            result = await asyncio.wait_for(
                loop.run_in_executor(self._executor, lambda: fn(*args, **kwargs)),
                timeout=self.settings.compute_timeout_seconds,
            )
        except TimeoutError as exc:
            raise ComputeTimeoutError("单次计算超时（> 5 秒），请适当减少样本量或模拟次数") from exc
        finally:
            sem.release()

        if cache_key:
            self._cache.set(cache_key, result)
        return result, False
