"""Cloud control regression tests; no live requests."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.aquawiz.api import AquaWizAPI, AquaWizAPIError
from custom_components.aquawiz.button import AquaWizCalibrationButton, AquaWizDisableCalibrationButton
from custom_components.aquawiz.const import CONF_DEVICE_ID
from custom_components.aquawiz.coordinator import AquaWizDataUpdateCoordinator
from custom_components.aquawiz.number import AquaWizCalibrationReference, AquaWizSettingNumber
from custom_components.aquawiz.settings import BY_KEY, decode, encode_changes, matches

SERIAL = "KH1-00-00001"
RAW = {"serial": SERIAL, "field5": "706", "field6": "70", "field8": "7500",
       "field10": "0", "field13": "12207", "field14": "4825", "field15": "1400",
       "field16": "1500", "field7": "41518"}


@pytest.mark.parametrize("key,value,field,expected", [
    ("target_kh", 7.8, "field8", "7800"),
    ("kh_tolerance", 1.25, "field15", "1250"),
    ("measurement_interval", 2, "field13", "22207"),
    ("sleep_start", 23, "field13", "12307"),
    ("sleep_end", 8, "field13", "12208"),
    ("ml_per_dkh", 711, "field5", "711"),
    ("max_dosing_per_hour", 0, "field6", "0"),
    ("dosing_container_remaining", 5000, "field14", "5000"),
    ("dosing_container_warning", 1550, "field16", "1550"),
    ("kh_calibration", 8.123, "field10", "8123"),
    ("kh_calibration", 0, "field10", "0"),
])
def test_all_settings(key, value, field, expected):
    result = encode_changes(key, value, RAW, SERIAL)
    assert result[field] == expected
    assert all(v == RAW[k] for k, v in result.items() if k != field)
    assert set(result) <= {"field5", "field6", "field8", "field10", "field13", "field14", "field15", "field16"}
    if key != "kh_calibration":
        assert decode(key, {**RAW, **result}, SERIAL) == value
    assert matches({**RAW, **result}, result)


def test_packed_kh2():
    serial = "KH2-00-00001"
    raw = {**RAW, "serial": serial, "field5": "007109", "field6": "0030021"}
    assert decode("ml_per_dkh", raw, serial) == 7
    assert decode("max_dosing_per_hour", raw, serial) == 3
    assert encode_changes("ml_per_dkh", 9, raw, serial)["field5"] == "009109"
    assert encode_changes("max_dosing_per_hour", 12, raw, serial)["field6"] == "0120021"
    assert encode_changes("dosing_container_remaining", 5000, raw, serial)["field5"] == "007109"
    with pytest.raises(ValueError):
        encode_changes("ml_per_dkh", 1000, raw, serial)


@pytest.mark.parametrize("key,value", [
    ("target_kh", float("nan")), ("target_kh", 0), ("target_kh", 7.1234),
    ("measurement_interval", 0), ("sleep_start", 24), ("dosing_container_warning", -1),
    ("max_dosing_per_hour", 2.5), ("kh_calibration", 1), ("kh_calibration", float("inf")),
])
def test_reject_invalid(key, value):
    with pytest.raises(ValueError):
        encode_changes(key, value, RAW, SERIAL)


def test_no_guessing_or_cross_device_writes():
    with pytest.raises(ValueError):
        encode_changes("target_kh", 8, {"field8": "7500"}, SERIAL)
    with pytest.raises(ValueError):
        encode_changes("target_kh", 8, {**RAW, "serial": "KH1-other"}, SERIAL)
    with pytest.raises(ValueError):
        encode_changes("target_kh", 8, RAW, "unknown")
    assert decode("measurement_interval", {"field13": "19999"}, SERIAL) is None
    assert not matches({"field8": 7500}, {"field8": "7600"})


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [200, 401, 403, 500, 307])
async def test_http_write_only_once(status):
    api = AquaWizAPI()
    api._access_token = "test-token"
    api._token_expires = datetime.now() + timedelta(hours=1)
    try:
        with patch("aiohttp.ClientSession.post") as post:
            response = AsyncMock(status=status)
            post.return_value.__aenter__.return_value = response
            if status == 200:
                await api.write_device_config("test", "secret", SERIAL, {"field10": "8100"})
            else:
                with pytest.raises(AquaWizAPIError):
                    await api.write_device_config("test", "secret", SERIAL, {"field10": "8100"})
            post.assert_called_once()
            assert post.call_args.args[0] == "https://server.aquawiz.net/api/v1/KH/start-config"
            assert post.call_args.kwargs["headers"] == {"Authorization": "Bearer test-token"}
            assert post.call_args.kwargs["json"] == {
                "user": "test", "token": {"access_token": "test-token"}, "serial": SERIAL, "field10": "8100"
            }
            assert post.call_args.kwargs["allow_redirects"] is False
    finally:
        await api.close()


@pytest.fixture
def coordinator(mock_config_entry):
    with patch("custom_components.aquawiz.coordinator.AquaWizAPI"):
        c = AquaWizDataUpdateCoordinator(MagicMock(), mock_config_entry)
    c._device_id = SERIAL
    c.api = AsyncMock()
    c.api.parse_device_config = AquaWizAPI().parse_device_config
    c.data = {"data": {"alkalinity": 8.1, "timestamp": "original"}, "device_id": SERIAL}
    c.async_set_updated_data = MagicMock(side_effect=lambda data: setattr(c, "data", data))
    c.async_update_listeners = MagicMock()
    return c


@pytest.mark.asyncio
async def test_coordinator_readback_and_preserve_measurement(coordinator):
    c = coordinator
    c.api.get_device_config.side_effect = [RAW, {**RAW, "field16": "1550"}]
    await c.async_write_setting("dosing_container_warning", 1550)
    assert c.api.get_device_config.await_count == 2
    c.api.write_device_config.assert_awaited_once()
    assert c.kh_settings["field16"] == 1550
    assert c.data["data"]["timestamp"] == "original"
    assert c.data["data"]["alkalinity"] == 8.1


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["write", "readback", "stale"])
async def test_failures_never_retry(coordinator, failure):
    c = coordinator
    c.api.get_device_config.side_effect = [
        RAW, AquaWizAPIError("offline") if failure == "readback" else RAW
    ]
    if failure == "write":
        c.api.write_device_config.side_effect = AquaWizAPIError("timeout")
    with pytest.raises(HomeAssistantError):
        await c.async_write_setting("target_kh", 8)
    c.api.write_device_config.assert_awaited_once()
    assert c.kh_settings.get("field8") != 8000


@pytest.mark.asyncio
async def test_preflight_invalid_sends_nothing(coordinator):
    coordinator.api.get_device_config.return_value = {"field8": 7500}
    with pytest.raises(HomeAssistantError):
        await coordinator.async_write_setting("target_kh", 8)
    coordinator.api.write_device_config.assert_not_awaited()


@pytest.mark.asyncio
async def test_noop_sends_nothing(coordinator):
    coordinator.api.get_device_config.return_value = RAW
    await coordinator.async_write_setting("target_kh", 7.5)
    coordinator.api.write_device_config.assert_not_awaited()


@pytest.mark.asyncio
async def test_reference_is_local_and_single_use(coordinator):
    c = coordinator
    c.async_write_setting = AsyncMock()
    entry = SimpleNamespace(data={CONF_DEVICE_ID: SERIAL})
    number = AquaWizCalibrationReference(c, entry)
    button = AquaWizCalibrationButton(c, entry)
    assert number.native_value is None
    await number.async_set_native_value(8.123)
    assert number.native_value == 8.123
    c.async_write_setting.assert_not_awaited()
    await button.async_press()
    c.async_write_setting.assert_awaited_once_with("kh_calibration", 8.123)
    assert number.native_value is None
    with pytest.raises(HomeAssistantError):
        await button.async_press()
    assert c.async_write_setting.await_count == 1
    await AquaWizDisableCalibrationButton(c, entry).async_press()
    c.async_write_setting.assert_awaited_with("kh_calibration", 0)


@pytest.mark.asyncio
async def test_number_is_cloud_readback_not_optimistic(coordinator):
    c = coordinator
    c.kh_settings = {key: float(value) for key, value in RAW.items() if key.startswith("field")}
    c.settings_read_utc = "now"
    c.async_write_setting = AsyncMock()
    number = AquaWizSettingNumber(c, SimpleNamespace(data={CONF_DEVICE_ID: SERIAL}), BY_KEY["target_kh"])
    assert number.native_value == 7.5
    await number.async_set_native_value(8)
    assert number.native_value == 7.5
    c.async_write_setting.assert_awaited_once_with("target_kh", 8)
