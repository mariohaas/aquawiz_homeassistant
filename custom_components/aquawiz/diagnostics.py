"""Export only numeric KH settings for comparison with the device UI."""
from __future__ import annotations

from datetime import datetime, timezone
from math import isfinite
import re


def numeric_settings(raw: dict) -> dict[str, float]:
    """Only numeric fieldN values, never the surrounding API payload."""
    settings = {}
    for key, value in raw.items():
        if not isinstance(key, str) or not re.fullmatch(r"field[0-9]+", key):
            continue
        if isinstance(value, bool):
            continue
        try:
            parsed = float(value)
        except (ValueError, TypeError, OverflowError):
            continue
        if isfinite(parsed):
            settings[key] = parsed
    return settings


def recent_measurements(previous: dict, response: dict) -> dict:
    """Keep up to six distinct graph samples across refreshes and midnight."""
    points = previous.copy()
    for row in response.get("results", []):
        if not isinstance(row, (list, tuple)) or len(row) < 2:
            continue
        stamp, raw = row[:2]
        if isinstance(stamp, bool) or not isinstance(stamp, (int, float)) or not isinstance(raw, dict):
            continue
        try:
            instant = datetime.fromtimestamp(stamp / 1000, timezone.utc)
        except (OverflowError, OSError, ValueError):
            continue
        fields = numeric_settings(raw)
        if fields:
            points[instant.isoformat()] = fields
    return {key: points[key] for key in sorted(points, reverse=True)[:6]}


async def async_get_config_entry_diagnostics(hass, entry) -> dict:
    """Report cached data only. No account data or extra API requests."""
    coordinator = entry.runtime_data
    return {
        "kh_settings": coordinator.kh_settings.copy(),
        "settings_read_utc": coordinator.settings_read_utc,
        "measurements": [
            {"timestamp_utc": stamp, "fields": fields.copy()}
            for stamp, fields in coordinator.diagnostic_samples.items()
        ],
    }
