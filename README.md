# AquaWiz Home Assistant Integration

This fork is based on [datalexum/aquawiz_homeassistant](https://github.com/datalexum/aquawiz_homeassistant). It preserves the `aquawiz` integration domain and existing entity unique IDs.

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/custom-components/hacs)

A Home Assistant integration for AquaWiz alkalinity monitors. Monitor KH, pH and dosing data and change documented device settings through the AquaWiz cloud.

> **⚠️ DISCLAIMER:** This is an **unofficial integration** created by the community. This project is **not affiliated with, endorsed by, or supported by AquaWiz**. Use at your own risk. For official support, please contact AquaWiz directly.

## Features

- **Real-time monitoring**: Track alkalinity (dKH), pH, pH(O), dosing volumes, and more
- **Calculated ΔpH**: Automatically calculates the difference between pH and pH(O)
- **Dosing insights**: See the actual ml dosed per measurement, dKH adjusted, total ml dosed today, and dosing container fill level
- **Device configuration**: Read settings and explicitly change supported KH1/KH2 configuration values via cloud controls
- **Historical data**: Backfills up to 7 days of historical data when first set up
- **Long-term storage**: All sensor data is stored in Home Assistant's recorder for long-term analysis
- **Configurable polling**: Adjustable update interval (default: 10 minutes)
- **Device integration**: Shows up as a single device with all sensors

## Installation

### Via HACS (Recommended)

1. Open HACS in Home Assistant
2. Go to "Integrations"
3. Click the three dots in the top right corner
4. Select "Custom repositories"
5. Add this repository URL and select "Integration" as the category
6. Click "Install"
7. Restart Home Assistant

### Manual Installation

1. Copy the `custom_components/aquawiz` folder to your Home Assistant's `custom_components` directory
2. Restart Home Assistant

## Configuration

1. Go to **Settings** → **Devices & Services** → **Add Integration**
2. Search for "AquaWiz"
3. Enter your AquaWiz credentials (username and password)
4. Select your device from the list
5. The integration will automatically start collecting data

### Options

After setup, you can configure the following options:

- **Update Interval**: How often to check for new data (60-3600 seconds, default: 600)

## Sensors

The integration creates the following sensors for your AquaWiz device:

### Measurement Sensors

| Sensor | Unit | Description |
|--------|------|-------------|
| Alkalinity | dKH | Current alkalinity level |
| pH | pH | Current pH level |
| pH(O) | pH | pH level after air saturation |
| ΔpH | pH | Calculated difference (pH - pH(O)) |

### Dosing Sensors

| Sensor | Unit | Description |
|--------|------|-------------|
| Dosing | mL | Amount dosed for the latest measurement |
| dKH Dosed | dKH | Alkalinity adjustment for the latest measurement |
| Dosing Today | mL | Total amount dosed today |
| Dosing Container Remaining | mL | Solution remaining in the dosing container |

### Device Configuration Sensors

| Sensor | Unit | Description |
|--------|------|-------------|
| Target KH | dKH | Configured target alkalinity |
| Maximum single dose | mL | Safety limit per dose (legacy entity ID retained; previously labelled per hour) |
| Dose factor | mL/dKH | Configured dosing factor |
| KH tolerance | dKH | Configured tolerance |
| Container warning threshold | mL | Configured low-fill warning threshold |
| Firmware version | — | Device firmware reported by the API |

### pH probe diagnostics

The unitless Life Factor is decoded from `field24` as the nearest integer to `field24 / 50` (e.g. 30560 → 611, verified against the ReefManager display). It is not a percentage or an estimate of remaining service life. The separate probe status reports:

- Below 100: Warning
- 100 to 999: Good
- 1000 or higher: Error (the display labels 1000 as an error)
- Missing or invalid reading: unknown

All measurement sensors remain read-only and preserve their existing IDs. Undecoded fields are not exposed as entities.

## Device controls / Gerätekonfiguration (ab 1.2.0)

The controls appear in the **Configuration / Konfiguration** section of the existing device. They are separate entities, so existing sensors, dashboards and automations continue working. Explicit changes are sent to the AquaWiz cloud; normal polling and installation never write settings.

| Einstellung | Cloud-Feld | Bedienung |
|---|---|---|
| Ziel-KH | field8 | dKH |
| KH-Warnschwelle (E-Mail) | field15 | dKH |
| Messintervall | field13 | 1–6 Stunden |
| Ruhezeit Beginn / Ende | field13 | Gerätezeit 0–23 Uhr |
| Dosierfaktor | field5 | mL/dKH |
| Maximale Dosierung | field6 | mL, 0 stoppt die Dosierung |
| Kanisterfüllstand | field14 | mL |
| Füllstandswarnschwelle | field16 | mL |
| KH-Kalibrierung | field10 | Referenzwert eingeben, dann „KH kalibrieren“ |
| KH-Kalibrierung deaktivieren | field10 | separater Button, sendet 0 |

Die maximale Dosierung ist in der AquaWiz-App als stündliches Limit dokumentiert; die ältere Anzeige bezeichnet sie als Einzeldosis. Bei stündlicher Messung fallen beide zusammen. Es wird dasselbe Feld geschrieben, ohne eine eigene Umrechnung oder neue Dosierlogik einzuführen. Die Füllstandswerte sind ganze mL; die Integration kennt das physische Kanistervolumen nicht.

**KH kalibrieren:** Einen unabhängig gemessenen KH-Referenzwert (2–20 dKH) eingeben. Erst der Button sendet die Anforderung. Der Referenzwert wird nach dem Auslösen geleert; eine weitere Kalibrierung erfordert eine neue Eingabe. „KH-Kalibrierung deaktivieren“ setzt die Cloud-Anforderung auf 0, ist aber kein pH-Reset. Die tatsächliche Übernahme erfolgt gewöhnlich beim nächsten Messzyklus bzw. über die physische SYNC-Funktion; die Kalibrierung kann ca. 30 Minuten beanspruchen.

**Sicherheit und Rückmeldung:** Vor jedem Schreibzugriff wird die Konfiguration frisch gelesen. Der API-Aufruf wird nicht automatisch wiederholt; anschließend werden die Cloud-Felder erneut abgefragt. Eine bestätigte Cloud-Konfiguration bedeutet noch nicht, dass die Hardware sie bereits übernommen hat. Bei unbestätigten Änderungen zuerst die nächste Messung abwarten und die tatsächlichen Werte prüfen. KH2-Pumpenkalibrierungsanteile werden beim Schreiben erhalten; unbekannte Modelle erhalten keine Aktoren. Bereits im laufenden Betrieb erfasste Dosierungen behalten ihren bisherigen Umrechnungsfaktor. Die historische Zuordnung vor einem Neustart bzw. während einer noch ausstehenden Geräteübernahme bleibt durch die verfügbaren Cloud-Daten begrenzt.

pH-Offset, pH-Zweipunktkalibrierung, pH-Reset und manuelles Auslösen einer Messung sind nicht implementiert, da kein entsprechender Cloud-Aufruf nachgewiesen ist.

API contract reference: [AquaWiz API reverse-engineering notes](https://github.com/stevestokes/AquaWizNotificationsApp/blob/main/docs/API_REVERSE_ENGINEERING.md). The API is unofficial; the implementation is covered by mocked tests but not yet verified by a live write on an actual controller.

## Data Storage

- All sensor readings are stored in Home Assistant's recorder database
- Historical data is automatically backfilled when the integration is first set up
- Data is preserved even if Home Assistant is offline for extended periods

## Troubleshooting

### Common Issues

**Invalid credentials**: Ensure your AquaWiz username and password are correct and that you can log in to the AquaWiz web interface.

**No devices found**: Make sure your AquaWiz device is properly registered to your account and visible in the AquaWiz web interface.

**Connection errors**: Check your internet connection and ensure Home Assistant can reach `server.aquawiz.net`.

### Debug Logging

To enable debug logging for troubleshooting:

```yaml
logger:
  logs:
    custom_components.aquawiz: debug
```

### Midnight and daylight saving time

Daily requests use Home Assistant's configured timezone and convert the start of the local calendar day to UTC. The integration keeps the most recent real measurement if the new day is temporarily empty, including after a restart. Today's reported dosing is calculated separately from the retained reading, and duplicate measurement timestamps are counted only once.

The existing `last_measurement` attribute remains in local wall-clock format for compatibility. Use the new `last_measurement_utc` attribute for unambiguous time comparisons, especially during daylight saving time transitions. Measurements are not interpolated or assigned a new timestamp. An actual API request failure still makes the sensors unavailable.

## Development

### Project Structure

```
├── custom_components/aquawiz/    # Home Assistant integration
│   ├── __init__.py              # Integration setup
│   ├── api.py                   # API client
│   ├── config_flow.py          # Configuration flow
│   ├── const.py                # Constants
│   ├── coordinator.py          # Data coordinator
│   ├── manifest.json           # Integration metadata
│   ├── sensor.py              # Sensor entities
│   └── translations/          # UI translations
│       ├── en.json
│       └── de.json
├── examples/                   # Example scripts
│   └── exploration.py         # API exploration script
├── tests/                     # Unit tests
│   ├── __init__.py
│   ├── conftest.py           # Test fixtures
│   ├── test_api.py           # API tests
│   ├── test_config_flow.py   # Config flow tests
│   └── test_coordinator.py   # Coordinator tests
├── .gitignore                # Git ignore rules
├── hacs.json                 # HACS metadata
├── pytest.ini               # Pytest configuration
├── requirements-test.txt     # Test dependencies
└── README.md                 # This file
```

### Running Tests

The pinned test environment uses Python 3.12 and Home Assistant 2025.1.4. This is a unit-test baseline, not a declaration of the newest supported Home Assistant release.

1. Install test dependencies:
   ```bash
   pip install -r requirements-test.txt
   ```

2. Run tests:
   ```bash
   pytest
   ```

3. Run tests with coverage:
   ```bash
   pytest --cov=custom_components.aquawiz
   ```

### API Exploration

The `examples/exploration.py` script demonstrates how to interact with the AquaWiz API directly. Create a `.env` file with your credentials:

```env
USERNAME=your_username
PASSWORD=your_password
DEVICE_ID=your_device_id
```

## Support

If you encounter any issues or have feature requests, please open an issue on GitHub.

## License

This project is licensed under the MIT License.
