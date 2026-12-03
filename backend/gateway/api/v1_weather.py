from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from gateway.api.deps import get_orchestrator
from gateway.security import Principal, require
from gateway.weather import OpenMeteoProvider

router = APIRouter(prefix="/weather", tags=["Weather"])
_provider = OpenMeteoProvider()


@router.get("/forecast")
async def forecast(place: str = Query(..., min_length=1, max_length=120), principal: Principal = Depends(require("weather:read"))):
    location = await _provider.resolve(place, "en")
    data = await _provider.forecast(float(location["latitude"]), float(location["longitude"]), location.get("timezone", "auto"))
    return {"location": location, "data": data}


@router.get("/health")
async def health(principal: Principal = Depends(require("weather:read"))):
    return {"status": "configured", "provider": _provider.name}
