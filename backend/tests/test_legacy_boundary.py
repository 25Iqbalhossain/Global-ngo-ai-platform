"""Production must never expose shared knowledge through anonymous legacy endpoints."""
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from gateway.app import create_app

def test_production_legacy_boundary(settings):
    config = settings.model_copy(update={"app_env": "production", "legacy_composer_requires_auth": False, "legacy_public_chat_enabled": True})
    client = TestClient(create_app(config))  # no lifespan or external services needed for route denial
    for path in ("/api/v1/chat", "/api/v1/chat/stream"):
        assert client.post(path, json={}).status_code == 404
    assert client.post("/api/report", json={}).status_code == 401
    with pytest.raises(WebSocketDisconnect) as error:
        with client.websocket_connect("/ws/chat"):
            pass
    assert error.value.code == 1008

def test_development_preserves_legacy_routes(settings):
    paths = create_app(settings).openapi()["paths"]
    assert "/api/v1/chat" in paths
    assert "/api/v1/chat/stream" in paths

def test_development_can_disable_widget(settings):
    config = settings.model_copy(update={"legacy_public_chat_enabled": False})
    assert "/api/v1/chat" not in create_app(config).openapi()["paths"]
