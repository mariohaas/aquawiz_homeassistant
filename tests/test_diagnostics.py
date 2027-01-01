from custom_components.aquawiz.diagnostics import numeric_settings


def test_numeric_settings():
    raw = {"field5": "12.75", "field16": 0, "field8": "NaN", "field10": None,
           "password": "123", "token": {}, "field1": 123, "field6": True}
    assert numeric_settings(raw) == {"field5": 12.75, "field16": 0}
