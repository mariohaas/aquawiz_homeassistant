from types import SimpleNamespace

import pytest

from custom_components.aquawiz.diagnostics import (
    async_get_config_entry_diagnostics, numeric_settings, recent_measurements,
)


def test_numeric_settings():
    raw = {"field5": "12.75", "field16": "1450", "field8": "NaN", "field10": None,
           "password": "123", "token": {}, "field1": 123, "field6": True,
           "field17": "inf", "field2x": 1, "field99": 0, "field7": {"secret": 1}}
    assert numeric_settings(raw) == {"field1": 123, "field5": 12.75, "field16": 1450, "field99": 0}


def test_recent_measurements():
    data = {"results": [[n * 1000, {"field23": n}] for n in reversed(range(8))]}
    points = recent_measurements({}, data)
    points = recent_measurements(points, {"results": [[7000, {"field23": "608", "user": 1}],
                                                      [None, {}], [1], [8000, {"field1": None}]]})
    assert list(points.values()) == [{"field23": n} for n in (608, 6, 5, 4, 3, 2)]
    assert recent_measurements(points, {"results": []}) == points


@pytest.mark.asyncio
async def test_export():
    coordinator = SimpleNamespace(kh_settings={"field16": 1450}, settings_read_utc="now",
                                  diagnostic_samples={"then": {"field24": 608}}, password="hidden")
    data = await async_get_config_entry_diagnostics(None, SimpleNamespace(runtime_data=coordinator))
    assert data == {"kh_settings": {"field16": 1450}, "settings_read_utc": "now",
                    "measurements": [{"timestamp_utc": "then", "fields": {"field24": 608}}]}
