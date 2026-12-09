import logging
import time
from typing import Any

import httpx

from .config import GOOGLE_MAPS_API_KEY

logger = logging.getLogger(__name__)
GEOCODE_URL = "https://maps.googleapis.com/maps/api/geocode/json"


class GoogleMapsAgent:
    cache_ttl_seconds = 86_400
    cache_limit = 256

    def __init__(self, api_key: str | None = None) -> None:
        self.api_key = GOOGLE_MAPS_API_KEY if api_key is None else api_key
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    async def geocode(self, location: str) -> dict[str, Any]:
        if not self.available:
            return {"status": "unavailable", "coordinates": None, "error": "GOOGLE_MAPS_API_KEY is not configured"}
        cache_key = " ".join(location.casefold().split())
        cached = self._cache.get(cache_key)
        if cached and cached[0] > time.monotonic():
            return {**cached[1], "coordinates": dict(cached[1]["coordinates"])}
        if cached:
            self._cache.pop(cache_key, None)
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                response = await client.get(
                    GEOCODE_URL,
                    params={"address": location, "key": self.api_key},
                )
                response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("Google Maps returned an invalid response")
            if payload.get("status") == "ZERO_RESULTS":
                return {
                    "status": "no_results",
                    "coordinates": None,
                    "error": "Google Maps could not resolve this location",
                }
            if payload.get("status") != "OK" or not payload.get("results"):
                return {
                    "status": "error",
                    "coordinates": None,
                    "error": "Google Maps could not complete location enrichment",
                }
            point = payload["results"][0]["geometry"]["location"]
            latitude, longitude = float(point["lat"]), float(point["lng"])
            if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                raise ValueError("Google Maps returned invalid coordinates")
            result = {
                "status": "ok",
                "coordinates": {"latitude": latitude, "longitude": longitude},
                "error": None,
            }
            if len(self._cache) >= self.cache_limit:
                self._cache.pop(next(iter(self._cache)))
            self._cache[cache_key] = (time.monotonic() + self.cache_ttl_seconds, result)
            return result
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
            logger.warning("Google Maps geocoding failed (%s)", type(exc).__name__)
            return {
                "status": "error",
                "coordinates": None,
                "error": "Google Maps location enrichment failed",
            }
