import asyncio

from app import maps
from app.maps import GoogleMapsAgent


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class FakeClient:
    def __init__(self, response):
        self.response = response
        self.params = None
        self.calls = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_value, traceback):
        return None

    async def get(self, url, params):
        self.calls += 1
        self.params = params
        return self.response


def test_google_maps_geocode_is_explicit_when_unconfigured():
    result = asyncio.run(GoogleMapsAgent(api_key="").geocode("Central library"))
    assert result["status"] == "unavailable"
    assert result["coordinates"] is None


def test_google_maps_geocode_returns_valid_coordinates(monkeypatch):
    client = FakeClient(FakeResponse({
        "status": "OK",
        "results": [{"geometry": {"location": {"lat": 37.422, "lng": -122.084}}}],
    }))
    monkeypatch.setattr(maps.httpx, "AsyncClient", lambda timeout: client)

    result = asyncio.run(GoogleMapsAgent(api_key="test-key").geocode("Central library"))

    assert result["status"] == "ok"
    assert result["coordinates"] == {"latitude": 37.422, "longitude": -122.084}
    assert client.params == {"address": "Central library", "key": "test-key"}


def test_google_maps_caches_successful_location_lookups(monkeypatch):
    client = FakeClient(FakeResponse({
        "status": "OK",
        "results": [{"geometry": {"location": {"lat": 37.422, "lng": -122.084}}}],
    }))
    monkeypatch.setattr(maps.httpx, "AsyncClient", lambda timeout: client)
    agent = GoogleMapsAgent(api_key="test-key")

    async def lookup_twice():
        first = await agent.geocode("Central library")
        second = await agent.geocode("  central   LIBRARY ")
        return first, second

    first, second = asyncio.run(lookup_twice())
    assert first["coordinates"] == second["coordinates"]
    assert client.calls == 1


def test_google_maps_geocode_reports_no_results_without_inventing_coordinates(monkeypatch):
    client = FakeClient(FakeResponse({"status": "ZERO_RESULTS", "results": []}))
    monkeypatch.setattr(maps.httpx, "AsyncClient", lambda timeout: client)

    result = asyncio.run(GoogleMapsAgent(api_key="test-key").geocode("No such place"))

    assert result["status"] == "no_results"
    assert result["coordinates"] is None
