"""Lightweight Prometheus / OpenMetrics text exposition for SmartWMS 3D (zero external dependency)."""

from __future__ import annotations

import re
import time
from collections import defaultdict

_START_TIME = time.monotonic()
_UUID_RE = re.compile(r"/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_CODE_RE = re.compile(r"/(QR-[A-Za-z0-9_-]+|LOT-[A-Za-z0-9_-]+)")


class MetricsRegistry:
    """In-process Prometheus counters & latency accumulators."""

    def __init__(self) -> None:
        self._http_total: dict[tuple[str, str, int], int] = defaultdict(int)
        self._http_dur_sum_ms: dict[str, float] = defaultdict(float)
        self._http_dur_count: dict[str, int] = defaultdict(int)

    @staticmethod
    def normalize_path(path: str) -> str:
        norm = _UUID_RE.sub("/:id", path)
        norm = _CODE_RE.sub("/:code", norm)
        return norm[:120]

    def record_http_request(self, method: str, path: str, status_code: int, duration_ms: float) -> None:
        group = self.normalize_path(path)
        self._http_total[(method, group, status_code)] += 1
        self._http_dur_sum_ms[group] += max(0.0, duration_ms)
        self._http_dur_count[group] += 1

    def render_prometheus(self, *, active_ws: int = 0, db_pool_size: int = 0, db_checked_out: int = 0) -> str:
        lines: list[str] = [
            "# HELP wms_process_uptime_seconds Process uptime in seconds",
            "# TYPE wms_process_uptime_seconds gauge",
            f"wms_process_uptime_seconds {time.monotonic() - _START_TIME:.2f}",
            "# HELP wms_active_websocket_connections Active WebSocket connections on this worker",
            "# TYPE wms_active_websocket_connections gauge",
            f"wms_active_websocket_connections {active_ws}",
            "# HELP wms_db_pool_size Configured SQLAlchemy connection pool size",
            "# TYPE wms_db_pool_size gauge",
            f"wms_db_pool_size {db_pool_size}",
            "# HELP wms_db_pool_checked_out Currently checked-out DB connections",
            "# TYPE wms_db_pool_checked_out gauge",
            f"wms_db_pool_checked_out {db_checked_out}",
            "# HELP wms_http_requests_total Total HTTP requests handled",
            "# TYPE wms_http_requests_total counter",
        ]
        for (method, path, code), count in sorted(self._http_total.items()):
            safe_path = path.replace('"', '\\"')
            lines.append(f'wms_http_requests_total{{method="{method}",path="{safe_path}",status="{code}"}} {count}')

        lines.extend(
            [
                "# HELP wms_http_request_duration_ms_sum Cumulative HTTP latency in milliseconds",
                "# TYPE wms_http_request_duration_ms_sum counter",
            ]
        )
        for path, total_ms in sorted(self._http_dur_sum_ms.items()):
            safe_path = path.replace('"', '\\"')
            lines.append(f'wms_http_request_duration_ms_sum{{path="{safe_path}"}} {total_ms:.2f}')

        lines.extend(
            [
                "# HELP wms_http_request_duration_ms_count Request count per normalized path",
                "# TYPE wms_http_request_duration_ms_count counter",
            ]
        )
        for path, cnt in sorted(self._http_dur_count.items()):
            safe_path = path.replace('"', '\\"')
            lines.append(f'wms_http_request_duration_ms_count{{path="{safe_path}"}} {cnt}')

        return "\n".join(lines) + "\n"


metrics_registry = MetricsRegistry()

