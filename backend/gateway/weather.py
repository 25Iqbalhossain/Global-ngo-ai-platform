"""Open-Meteo weather adapter and NGO-safe weather agent.

Forecast measurements come only from the provider response; this module never asks an LLM to
invent meteorological values or official warnings.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

import httpx

from gateway.agents.base import Agent, AgentContext, AgentResult
from gateway.errors import BadRequest, SubsystemUnavailable


class OpenMeteoProvider:
    name = "open-meteo"
    forecast_url = "https://api.open-meteo.com/v1/forecast"
    geocode_url = "https://geocoding-api.open-meteo.com/v1/search"

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None, timeout: float = 12.0):
        self.client = httpx.AsyncClient(timeout=timeout, transport=transport, follow_redirects=False)

    async def resolve(self, place: str, language: str = "en") -> dict[str, Any]:
        response = await self.client.get(self.geocode_url, params={"name": place[:120], "count": 5, "language": language, "format": "json"})
        response.raise_for_status()
        results = response.json().get("results") or []
        if not results:
            raise BadRequest(f"Could not resolve weather location '{place}'.")
        if len(results) > 1 and results[0].get("name", "").lower() == results[1].get("name", "").lower():
            raise BadRequest("Weather location is ambiguous; include a district or country.")
        return results[0]

    async def forecast(self, latitude: float, longitude: float, timezone_name: str = "auto", days: int = 7) -> dict[str, Any]:
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise BadRequest("Invalid latitude or longitude.")
        days = min(max(days, 1), 16)
        params = {
            "latitude": latitude, "longitude": longitude, "timezone": timezone_name, "forecast_days": days,
            "current": "temperature_2m,relative_humidity_2m,apparent_temperature,precipitation,rain,weather_code,cloud_cover,pressure_msl,wind_speed_10m,wind_direction_10m,wind_gusts_10m",
            "hourly": "temperature_2m,apparent_temperature,precipitation_probability,precipitation,rain,weather_code,relative_humidity_2m,wind_speed_10m,wind_gusts_10m",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,apparent_temperature_max,apparent_temperature_min,precipitation_sum,precipitation_probability_max,wind_speed_10m_max,wind_gusts_10m_max,sunrise,sunset",
        }
        response = await self.client.get(self.forecast_url, params=params)
        response.raise_for_status()
        payload = response.json()
        payload["retrieved_at"] = datetime.now(timezone.utc).isoformat()
        payload["source"] = self.name
        return payload

    async def close(self) -> None:
        await self.client.aclose()


class WeatherAgent(Agent):
    id = "weather"
    name = "Weather & Climate Intelligence Agent"
    description = "Provides sourced weather forecasts and bounded NGO field-operation guidance."
    permission = "weather:read"
    capabilities = ("current weather", "hourly forecast", "daily forecast", "location resolution", "field operations")
    example_prompts = ("What is the weather in Sylhet tomorrow?", "Is tomorrow suitable for a field visit in Dhaka?")

    def __init__(self, provider: OpenMeteoProvider | None = None, enabled: bool = True):
        self.provider = provider or OpenMeteoProvider()
        self.enabled = enabled

    async def run(self, query: str, ctx: AgentContext) -> AgentResult:
        if not self.enabled:
            return AgentResult(agent_id=self.id, answer="Weather intelligence is disabled by an administrator.", grounded=False)
        place = query.replace("weather", "").replace("forecast", "").replace("tomorrow", "").strip(" ?,.:") or "Dhaka"
        try:
            location = await self.provider.resolve(place, "bn" if ctx.language in {"bangla", "banglish", "mixed-bn"} else "en")
            data = await self.provider.forecast(float(location["latitude"]), float(location["longitude"]), location.get("timezone", "auto"))
        except (httpx.HTTPError, TimeoutError) as exc:
            raise SubsystemUnavailable("weather", f"provider request failed: {type(exc).__name__}") from exc
        current = data.get("current") or {}
        answer = f"Weather for {location.get('name', place)}: {current.get('temperature_2m', 'unavailable')}°C, wind {current.get('wind_speed_10m', 'unavailable')} km/h."
        return AgentResult(agent_id=self.id, answer=answer, grounded=True,
            sources=[{"type": "web", "title": "Open-Meteo Forecast API", "url": "https://open-meteo.com/en/docs", "snippet": "Forecast provider response", "agent": self.id}],
            meta={"location": location, "weather": data, "limitations": ["Forecast data is not an official disaster warning."]})

    async def health(self) -> dict:
        return {"status": "ok" if self.enabled else "disabled", "provider": self.provider.name}

