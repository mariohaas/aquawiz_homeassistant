"""Tests for AquaWiz API client."""
import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch
import aiohttp

from custom_components.aquawiz.api import (
    AquaWizAPI,
    AquaWizAPIError,
    AquaWizAuthError,
)


class TestAquaWizAPI:
    """Test the AquaWiz API client."""

    @pytest.fixture
    def api_client(self):
        """Create API client fixture."""
        return AquaWizAPI()

    @pytest.mark.asyncio
    async def test_authenticate_success(self, api_client, mock_api_auth_response):
        """Test successful authentication."""
        with patch('aiohttp.ClientSession.post') as mock_post:
            mock_response = AsyncMock()
            mock_response.status = 200
            mock_response.json.return_value = mock_api_auth_response
            mock_post.return_value.__aenter__.return_value = mock_response

            result = await api_client.authenticate("test@example.com", "testpass")

            assert result == mock_api_auth_response
            assert api_client._access_token == "test_token_123"
            assert api_client._token_expires is not None

    @pytest.mark.asyncio
    async def test_authenticate_invalid_credentials(self, api_client):
        """Test authentication with invalid credentials."""
        with patch('aiohttp.ClientSession.post') as mock_post:
            mock_response = AsyncMock()
            mock_response.status = 401
            mock_post.return_value.__aenter__.return_value = mock_response

            with pytest.raises(AquaWizAuthError, match="Invalid credentials"):
                await api_client.authenticate("test@example.com", "wrongpass")

    @pytest.mark.asyncio
    async def test_authenticate_api_error(self, api_client):
        """Test authentication with API error."""
        with patch('aiohttp.ClientSession.post') as mock_post:
            mock_response = AsyncMock()
            mock_response.status = 500
            mock_response.text.return_value = "Internal Server Error"
            mock_post.return_value.__aenter__.return_value = mock_response

            with pytest.raises(AquaWizAPIError, match="Authentication failed: 500"):
                await api_client.authenticate("test@example.com", "testpass")

    @pytest.mark.asyncio
    async def test_authenticate_connection_error(self, api_client):
        """Test authentication with connection error."""
        with patch('aiohttp.ClientSession.post') as mock_post:
            mock_post.side_effect = aiohttp.ClientError("Connection failed")

            with pytest.raises(AquaWizAPIError, match="Connection error"):
                await api_client.authenticate("test@example.com", "testpass")

    @pytest.mark.asyncio
    async def test_get_device_data_success(self, api_client, mock_api_data_response):
        """Test successful device data retrieval."""
        # Set up authenticated state
        api_client._access_token = "test_token_123"
        api_client._token_expires = datetime.now() + timedelta(hours=1)

        with patch('aiohttp.ClientSession.get') as mock_get:
            mock_response = AsyncMock()
            mock_response.status = 200
            mock_response.json.return_value = mock_api_data_response
            mock_get.return_value.__aenter__.return_value = mock_response

            result = await api_client.get_device_data(
                "test@example.com", "testpass", "test_device_123"
            )

            assert result == mock_api_data_response

    @pytest.mark.asyncio
    async def test_get_device_data_token_refresh(self, api_client, mock_api_auth_response, mock_api_data_response):
        """Test device data retrieval with token refresh."""
        # Set up expired token
        api_client._access_token = "old_token"
        api_client._token_expires = datetime.now() - timedelta(hours=1)

        with patch('aiohttp.ClientSession.post') as mock_post, \
             patch('aiohttp.ClientSession.get') as mock_get:
            
            # Mock authentication response
            mock_auth_response = AsyncMock()
            mock_auth_response.status = 200
            mock_auth_response.json.return_value = mock_api_auth_response
            mock_post.return_value.__aenter__.return_value = mock_auth_response

            # Mock data response
            mock_data_response = AsyncMock()
            mock_data_response.status = 200
            mock_data_response.json.return_value = mock_api_data_response
            mock_get.return_value.__aenter__.return_value = mock_data_response

            result = await api_client.get_device_data(
                "test@example.com", "testpass", "test_device_123"
            )

            assert result == mock_api_data_response
            assert api_client._access_token == "test_token_123"

    @pytest.mark.asyncio
    async def test_parse_sensor_data(self, api_client, mock_api_data_response):
        """Test parsing of sensor data with ml_per_dkh."""
        ml_per_dkh = 582
        parsed_data = api_client.parse_sensor_data(mock_api_data_response, ml_per_dkh)

        assert len(parsed_data) == 1
        data_point = parsed_data[0]

        assert data_point["alkalinity"] == 8.5
        assert data_point["dkh_dosed"] == 2.5
        assert data_point["dosing"] == 2.5 * 582  # dkh_dosed * ml_per_dkh
        assert data_point["ph"] == 8.2
        assert data_point["ph_o"] == 8.1
        assert data_point["delta_ph"] == 0.1
        assert isinstance(data_point["timestamp"], datetime)

    @pytest.mark.asyncio
    async def test_parse_sensor_data_no_ml_per_dkh(self, api_client, mock_api_data_response):
        """Test parsing of sensor data without ml_per_dkh defaults dosing to 0."""
        parsed_data = api_client.parse_sensor_data(mock_api_data_response)

        assert len(parsed_data) == 1
        data_point = parsed_data[0]

        assert data_point["dkh_dosed"] == 2.5
        assert data_point["dosing"] == 0  # 2.5 * 0

    @pytest.mark.asyncio
    async def test_parse_sensor_data_empty(self, api_client):
        """Test parsing of empty sensor data."""
        empty_response = {"results": []}
        parsed_data = api_client.parse_sensor_data(empty_response)

        assert parsed_data == []

    @pytest.mark.asyncio
    async def test_get_device_config_success(self, api_client, mock_api_config_response):
        """Test successful device config retrieval."""
        api_client._access_token = "test_token_123"
        api_client._token_expires = datetime.now() + timedelta(hours=1)

        with patch('aiohttp.ClientSession.post') as mock_post:
            mock_response = AsyncMock()
            mock_response.status = 200
            mock_response.json.return_value = mock_api_config_response
            mock_post.return_value.__aenter__.return_value = mock_response

            result = await api_client.get_device_config(
                "test@example.com", "testpass", "test_device_123"
            )

            assert result == mock_api_config_response

    @pytest.mark.asyncio
    async def test_get_device_config_error(self, api_client):
        """Test device config retrieval with error."""
        api_client._access_token = "test_token_123"
        api_client._token_expires = datetime.now() + timedelta(hours=1)

        with patch('aiohttp.ClientSession.post') as mock_post:
            mock_response = AsyncMock()
            mock_response.status = 500
            mock_response.text.return_value = "Internal Server Error"
            mock_post.return_value.__aenter__.return_value = mock_response

            with pytest.raises(AquaWizAPIError, match="Device config request failed: 500"):
                await api_client.get_device_config(
                    "test@example.com", "testpass", "test_device_123"
                )

    def test_parse_device_config(self, api_client, mock_api_config_response):
        """Test parsing of device config."""
        config = api_client.parse_device_config(mock_api_config_response)

        assert config["ml_per_dkh"] == 582
        assert config["dosing_container_remaining"] == 671
        assert config["max_dosing_per_hour"] == 41
        assert config["target_kh"] == 7.2

    @pytest.mark.asyncio
    async def test_get_historical_data(self, api_client, mock_api_data_response):
        """Test historical data retrieval."""
        api_client._access_token = "test_token_123"
        api_client._token_expires = datetime.now() + timedelta(hours=1)

        start_date = datetime(2024, 2, 1)
        end_date = datetime(2024, 2, 2)

        with patch('aiohttp.ClientSession.get') as mock_get, \
             patch('asyncio.sleep', new_callable=AsyncMock):
            
            mock_response = AsyncMock()
            mock_response.status = 200
            mock_response.json.return_value = mock_api_data_response
            mock_get.return_value.__aenter__.return_value = mock_response

            result = await api_client.get_historical_data(
                "test@example.com", "testpass", "test_device_123", start_date, end_date
            )

            # Should make 2 requests (one for each day)
            assert len(result) == 2
            assert mock_get.call_count == 2

    @pytest.mark.asyncio
    async def test_close_session(self, api_client):
        """Test session closure."""
        # Mock session
        mock_session = AsyncMock()
        mock_session.closed = False
        api_client._session = mock_session

        await api_client.close()
        
        mock_session.close.assert_called_once()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("local_date,expected", [
        ((2026, 1, 1), "2025-12-31T23:00:00.000Z"),
        ((2026, 7, 1), "2026-06-30T22:00:00.000Z"),
    ])
    async def test_graph_uses_utc_for_local_midnight(self, api_client, local_date, expected):
        from zoneinfo import ZoneInfo
        tz = ZoneInfo("Europe/Berlin")
        api_client._access_token = "test_token"
        api_client._token_expires = datetime.now() + timedelta(hours=1)
        with patch("aiohttp.ClientSession.get") as mock_get, patch("custom_components.aquawiz.api.dt_util.now", return_value=datetime(*local_date, 0, 5, tzinfo=tz)):
            response = AsyncMock()
            response.status = 200
            response.json.return_value = {"results": []}
            mock_get.return_value.__aenter__.return_value = response
            await api_client.get_device_data("user", "password", "device")
            assert mock_get.call_args.args[0].endswith(f"?date={expected}")
        await api_client.close()

    @pytest.mark.asyncio
    async def test_25_hour_day_queries_second_window_and_deduplicates(self, api_client):
        from datetime import UTC, date
        from zoneinfo import ZoneInfo
        tz = ZoneInfo("Europe/Berlin")
        day = date(2026, 10, 25)
        start = datetime(2026, 10, 24, 22, tzinfo=UTC)
        first = datetime(2026, 10, 25, 0, 30, tzinfo=UTC)
        second = datetime(2026, 10, 25, 1, 30, tzinfo=UTC)
        last = datetime(2026, 10, 25, 22, 30, tzinfo=UTC)
        following_day = datetime(2026, 10, 25, 23, tzinfo=UTC)
        row = lambda stamp: [int(stamp.timestamp() * 1000), {"field22": 8000}]
        with patch.object(api_client, "get_device_data", new_callable=AsyncMock) as fetch:
            fetch.side_effect = [{"results": [row(second), row(first)]}, {"results": [row(second), row(last), row(following_day)]}]
            result = await api_client.get_local_day_data("user", "password", "device", day, tz, following_day)
            assert [call.args[3] for call in fetch.call_args_list] == [start, start + timedelta(days=1)]
            parsed = api_client.parse_sensor_data(result)
            assert [point["timestamp"] for point in parsed] == [first, second, last]

    @pytest.mark.asyncio
    async def test_23_hour_day_excludes_next_local_day(self, api_client):
        from datetime import UTC, date
        from zoneinfo import ZoneInfo
        tz = ZoneInfo("Europe/Berlin")
        day = date(2026, 3, 29)
        last = datetime(2026, 3, 29, 21, 59, tzinfo=UTC)
        next_day = datetime(2026, 3, 29, 22, tzinfo=UTC)
        row = lambda stamp: [int(stamp.timestamp() * 1000), {"field22": 8000}]
        with patch.object(api_client, "get_device_data", new_callable=AsyncMock) as fetch:
            fetch.return_value = {"results": [row(last), row(next_day)]}
            result = await api_client.get_local_day_data("user", "password", "device", day, tz, next_day)
            assert fetch.call_count == 1
            assert api_client.parse_sensor_data(result)[0]["timestamp"] == last
            assert result["sample_size"] == 1


@pytest.mark.parametrize("raw,expected,status", [
    (30560, 611, "good"),
    ("30560", 611, "good"),
    (0, 0, "warning"),
    (4950, 99, "warning"),
    (5000, 100, "good"),
    (49950, 999, "good"),
    (50000, 1000, "error"),
    (51000, 1020, "error"),
    (None, None, None),
    ("invalid", None, None),
    (float("nan"), None, None),
    (-1, None, None),
    (True, None, None),
])
def test_probe_life_factor(raw, expected, status):
    point = AquaWizAPI().parse_sensor_data({
        "results": [[0, {"field24": raw}]]
    })[0]
    assert point["life_factor"] == expected
    assert point["probe_status"] == status


def test_confirmed_device_fields():
    config = AquaWizAPI().parse_device_config({
        "field5": 706, "field6": 70, "field7": 41518,
        "field8": 7500, "field14": 4825, "field15": 1400,
        "field16": 1500,
    })
    assert config["firmware_version"] == "41518"
    assert config["kh_tolerance"] == 1.4
    assert config["dosing_container_warning"] == 1500
    assert config["max_dosing_per_hour"] == 70


def test_missing_optional_config_fields_are_unknown():
    config = AquaWizAPI().parse_device_config({})
    assert config["firmware_version"] is None
    assert config["kh_tolerance"] is None
    assert config["dosing_container_warning"] is None
