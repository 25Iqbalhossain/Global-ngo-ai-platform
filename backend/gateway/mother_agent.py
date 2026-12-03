"""Typed primitives for the NGO Mother Agent.

This module deliberately contains no model-driven authorization and no dynamic imports. Registry
entries are trusted runtime objects; plans are validated before a handler can execute.
"""
from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Mapping

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class AgentMetadata(BaseModel):
    model_config = ConfigDict(frozen=True)
    agent_id: str = Field(min_length=1, max_length=80, pattern=r"^[a-z][a-z0-9_-]*$")
    name: str
    version: str
    description: str
    capabilities: tuple[str, ...] = ()
    languages: tuple[str, ...] = ("en",)
    required_permissions: tuple[str, ...] = ()
    timeout_seconds: float = Field(default=60, gt=0, le=600)
    cost_per_execution: float = Field(default=0, ge=0)
    administrative_state: str = "enabled"
    health: str = "unknown"
    configuration_readiness: str = "configured"


class ExecutionContext(BaseModel):
    model_config = ConfigDict(frozen=True)
    user_id: str
    tenant_id: int
    workspace_id: str | None = None
    conversation_id: str
    execution_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    trace_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    permissions: frozenset[str] = frozenset()
    approved_data_sources: tuple[str, ...] = ()
    deadline_epoch: float
    token_budget: int = Field(default=4000, gt=0, le=200_000)
    cost_budget: float = Field(default=1.0, ge=0, le=10_000)

    def require(self, permissions: tuple[str, ...]) -> None:
        missing = set(permissions) - set(self.permissions)
        if missing:
            raise PermissionError(f"missing permissions: {', '.join(sorted(missing))}")

    def ensure_time(self) -> None:
        if time.time() >= self.deadline_epoch:
            raise TimeoutError("mother-agent execution deadline exceeded")


class AgentInput(BaseModel):
    objective: str = Field(min_length=1, max_length=4000)
    parameters: dict[str, Any] = Field(default_factory=dict)


class AgentOutput(BaseModel):
    agent_id: str
    status: str
    result: Any = None
    narrative: str = ""
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    citations: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error: str | None = None
    duration_ms: int = 0
    token_usage: int = 0
    estimated_cost: float = 0


class RegisteredAgent:
    """Trusted adapter. User input may configure metadata, never the callable itself."""

    def __init__(self, metadata: AgentMetadata, handler: Callable[[AgentInput, ExecutionContext], Awaitable[AgentOutput]]):
        self.metadata = metadata
        self.handler = handler

    def describe(self) -> AgentMetadata:
        return self.metadata

    async def check_health(self) -> dict[str, Any]:
        return {"status": self.metadata.health}

    async def execute(self, request: AgentInput, context: ExecutionContext) -> AgentOutput:
        context.ensure_time()
        context.require(self.metadata.required_permissions)
        if self.metadata.administrative_state != "enabled":
            raise RuntimeError(f"agent {self.metadata.agent_id} is {self.metadata.administrative_state}")
        if self.metadata.health not in {"healthy", "unknown"}:
            raise RuntimeError(f"agent {self.metadata.agent_id} is unavailable")
        started = time.perf_counter()
        out = await asyncio.wait_for(self.handler(request, context), self.metadata.timeout_seconds)
        return out.model_copy(update={"duration_ms": round((time.perf_counter() - started) * 1000)})


class AgentRegistry:
    def __init__(self) -> None:
        self._agents: dict[int, dict[str, RegisteredAgent]] = {}

    def register(self, tenant_id: int, agent: RegisteredAgent) -> None:
        self._agents.setdefault(tenant_id, {})[agent.metadata.agent_id] = agent

    def discover(self, tenant_id: int, capabilities: set[str] | None = None) -> list[RegisteredAgent]:
        agents = list(self._agents.get(tenant_id, {}).values())
        if not capabilities:
            return agents
        return [a for a in agents if capabilities.issubset(set(a.metadata.capabilities))]

    def get(self, tenant_id: int, agent_id: str) -> RegisteredAgent | None:
        return self._agents.get(tenant_id, {}).get(agent_id)


class Task(BaseModel):
    task_id: str
    agent_id: str
    objective: str
    dependencies: tuple[str, ...] = ()
    timeout_seconds: float = Field(default=60, gt=0, le=600)
    retry_limit: int = Field(default=0, ge=0, le=3)


class ExecutionPlan(BaseModel):
    tasks: list[Task] = Field(min_length=1, max_length=20)
    max_concurrency: int = Field(default=4, ge=1, le=10)

    def validate_graph(self) -> None:
        ids = [t.task_id for t in self.tasks]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate task id")
        known = set(ids)
        if any(dep not in known for t in self.tasks for dep in t.dependencies):
            raise ValueError("task dependency does not exist")
        visiting: set[str] = set(); visited: set[str] = set()
        by_id = {t.task_id: t for t in self.tasks}
        def visit(task_id: str) -> None:
            if task_id in visiting: raise ValueError("circular task dependency")
            if task_id in visited: return
            visiting.add(task_id)
            for dep in by_id[task_id].dependencies: visit(dep)
            visiting.remove(task_id); visited.add(task_id)
        for task_id in ids: visit(task_id)


class MotherExecutor:
    def __init__(self, registry: AgentRegistry): self.registry = registry

    async def execute(self, tenant_id: int, plan: ExecutionPlan, context: ExecutionContext) -> dict[str, AgentOutput]:
        plan.validate_graph(); context.ensure_time()
        results: dict[str, AgentOutput] = {}
        pending = {t.task_id: t for t in plan.tasks}
        while pending:
            ready = [t for t in pending.values() if all(d in results for d in t.dependencies)]
            if not ready: raise ValueError("execution graph cannot make progress")
            sem = asyncio.Semaphore(plan.max_concurrency)
            async def run(task: Task) -> tuple[str, AgentOutput]:
                async with sem:
                    agent = self.registry.get(tenant_id, task.agent_id)
                    if agent is None: raise LookupError(f"agent not registered: {task.agent_id}")
                    request = AgentInput(objective=task.objective, parameters={"dependencies": {d: results[d].model_dump() for d in task.dependencies}})
                    for attempt in range(task.retry_limit + 1):
                        try: return task.task_id, await agent.execute(request, context)
                        except (TimeoutError, RuntimeError) as exc:
                            if attempt >= task.retry_limit: raise exc
                    raise AssertionError("unreachable")
            for task_id, output in await asyncio.gather(*(run(t) for t in ready)):
                results[task_id] = output; pending.pop(task_id)
        return results
