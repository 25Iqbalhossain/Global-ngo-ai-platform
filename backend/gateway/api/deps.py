from __future__ import annotations

from fastapi import Request

from gateway.orchestrator.orchestrator import AgentOrchestrator
from gateway.services import Services


def get_services(request: Request) -> Services:
    return request.app.state.services


def get_orchestrator(request: Request) -> AgentOrchestrator:
    return request.app.state.orchestrator
