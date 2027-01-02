"""Cloud configuration encoding recovered from the official AquaWiz app.

Reference: stevestokes/AquaWizNotificationsApp/docs/API_REVERSE_ENGINEERING.md.
Only documented fields can be written. The app submits settings in two groups.
"""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any


@dataclass(frozen=True)
class Setting:
    key: str
    field: str
    minimum: float
    maximum: float
    step: float
    unit: str
    icon: str


SETTINGS = (
    Setting("target_kh", "field8", 2, 20, .001, "dKH", "mdi:target"),
    Setting("kh_tolerance", "field15", 0, 20, .001, "dKH", "mdi:plus-minus-variant"),
    Setting("measurement_interval", "field13", 1, 6, 1, "h", "mdi:timer-outline"),
    Setting("sleep_start", "field13", 0, 23, 1, "h", "mdi:weather-night"),
    Setting("sleep_end", "field13", 0, 23, 1, "h", "mdi:weather-sunset-up"),
    Setting("ml_per_dkh", "field5", 0, 100000, 1, "mL/dKH", "mdi:eyedropper"),
    Setting("max_dosing_per_hour", "field6", 0, 100000, 1, "mL", "mdi:speedometer"),
    Setting("dosing_container_remaining", "field14", 0, 100000, 1, "mL", "mdi:beaker-outline"),
    Setting("dosing_container_warning", "field16", 0, 100000, 1, "mL", "mdi:beaker-alert-outline"),
)
BY_KEY = {setting.key: setting for setting in SETTINGS}
TARGET_FIELDS = ("field8", "field15", "field13")
DOSING_FIELDS = ("field5", "field6", "field14", "field16")
WRITABLE_FIELDS = frozenset((*TARGET_FIELDS, *DOSING_FIELDS, "field10"))


def supports_writes(serial: str) -> bool:
    """Only enable actuators for identified KH1/KH2 devices."""
    return serial.upper().startswith(("KH1-", "KH2-"))


def _integer(raw: Any) -> int:
    if isinstance(raw, bool):
        raise ValueError("Invalid cloud setting")
    try:
        value = Decimal(str(raw))
        if not value.is_finite() or value < 0 or value != value.to_integral_value():
            raise ValueError("Invalid cloud setting")
        return int(value)
    except (InvalidOperation, TypeError, OverflowError) as exc:
        raise ValueError("Invalid cloud setting") from exc


def _schedule(raw: Any) -> tuple[int, int, int]:
    encoded = str(_integer(raw))
    if len(encoded) != 5:
        raise ValueError("Invalid measurement schedule")
    interval, start, end = int(encoded[0]), int(encoded[1:3]), int(encoded[3:])
    if not (1 <= interval <= 6 and 0 <= start <= 23 and 0 <= end <= 23):
        raise ValueError("Invalid measurement schedule")
    return interval, start, end


def maximum(setting: Setting, serial: str) -> float:
    if serial.upper().startswith("KH2-") and setting.field in ("field5", "field6"):
        return 999
    return setting.maximum


def decode(key: str, raw: dict, serial: str) -> float | None:
    """Return a real cloud value or None, never a fabricated default."""
    try:
        setting = BY_KEY[key]
        value = _integer(raw[setting.field])
        if setting.field == "field13":
            return _schedule(value)[("measurement_interval", "sleep_start", "sleep_end").index(key)]
        if setting.field in ("field8", "field15"):
            return value / 1000
        if serial.upper().startswith("KH2-"):
            if setting.field == "field5":
                return value // 1000
            if setting.field == "field6":
                return value // 10000
        return value
    except (KeyError, ValueError, OverflowError):
        return None


def _validated(value: float, minimum: float, maximum: float, step: float) -> Decimal:
    try:
        result = Decimal(str(value))
        if (not result.is_finite() or not Decimal(str(minimum)) <= result <= Decimal(str(maximum))
                or result % Decimal(str(step)) != 0):
            raise ValueError("Value outside supported range or precision")
        return result
    except (InvalidOperation, TypeError) as exc:
        raise ValueError("Invalid numeric value") from exc


def validate_calibration(value: float) -> str:
    """Zero disables calibration; a measured reference must be 2–20 dKH."""
    if value == 0 and not isinstance(value, bool):
        return "0"
    return str(int(_validated(value, 2, 20, .001) * 1000))


def encode_changes(key: str, value: float, raw: dict, serial: str) -> dict[str, str]:
    """Build the same grouped payloads as the app using freshly read fields."""
    if not supports_writes(serial):
        raise ValueError("Unsupported AquaWiz device model")
    if str(raw.get("serial", serial)).upper() != serial.upper():
        raise ValueError("Controller serial does not match")
    if key == "kh_calibration":
        return {"field10": validate_calibration(value)}
    setting = BY_KEY[key]
    number = _validated(value, setting.minimum, maximum(setting, serial), setting.step)
    # Do not replace missing settings with zero or discard packed calibration data.
    group = TARGET_FIELDS if setting.field in TARGET_FIELDS else DOSING_FIELDS
    try:
        payload = {field: str(_integer(raw[field])) for field in group}
    except KeyError as exc:
        raise ValueError("Cloud did not return all required settings") from exc
    if group == TARGET_FIELDS:
        interval, start, end = _schedule(raw["field13"])
        if _integer(raw["field8"]) == 0 and key != "target_kh":
            raise ValueError("Cloud target KH is invalid")
        if setting.field == "field13":
            values = [interval, start, end]
            values[("measurement_interval", "sleep_start", "sleep_end").index(key)] = int(number)
            payload["field13"] = f"{values[0]}{values[1]:02d}{values[2]:02d}"
        else:
            payload[setting.field] = str(int(number * 1000))
    elif serial.upper().startswith("KH2-") and setting.field in ("field5", "field6"):
        width = 3 if setting.field == "field5" else 4
        suffix = _integer(raw[setting.field]) % 10**width
        payload[setting.field] = f"{int(number):03d}{suffix:0{width}d}"
    else:
        payload[setting.field] = str(int(number))
    # Preserve the width of unchanged KH2 packed fields as well.
    if group == DOSING_FIELDS and serial.upper().startswith("KH2-"):
        payload["field5"] = payload["field5"].zfill(6)
        payload["field6"] = payload["field6"].zfill(7)
    return payload


def matches(raw: dict, expected: dict[str, str]) -> bool:
    """Compare exact numerical values, tolerating JSON string/number encoding."""
    try:
        return all(_integer(raw[field]) == _integer(value) for field, value in expected.items())
    except (KeyError, ValueError):
        return False
