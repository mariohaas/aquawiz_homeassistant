"""Export only numeric KH settings for comparison with the device UI."""
from __future__ import annotations

from math import isfinite


def numeric_settings(raw: dict) -> dict[str, float]:
    """Restrict the export to observed configuration keys."""
    settings = {}
    for number in (5, 6, 7, 8, 9, 10, 13, 14, 15, 16):
        key = f"field{number}"
        value = raw.get(key)
        if isinstance(value, bool):
            continue
        try:
            parsed = float(value)
        except (ValueError, TypeError, OverflowError):
            continue
        if isfinite(parsed):
            settings[key] = parsed
    return settings


async def async_get_config_entry_diagnostics(hass, entry) -> dict:
    """No additional API request or account data."""
    return {"kh_settings": entry.runtime_data.kh_settings.copy()}
