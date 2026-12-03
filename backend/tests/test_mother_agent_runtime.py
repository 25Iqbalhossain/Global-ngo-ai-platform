import asyncio
import time

import pytest

from gateway.mother_agent import (AgentInput, AgentMetadata, AgentOutput, AgentRegistry, ExecutionContext,
                                  ExecutionPlan, MotherExecutor, RegisteredAgent, Task)


def ctx(perms=("analytics:run",)):
    return ExecutionContext(user_id="u", tenant_id=7, conversation_id="c", permissions=frozenset(perms), deadline_epoch=time.time()+5)


def agent(agent_id, caps, fn, perms=("analytics:run",)):
    return RegisteredAgent(AgentMetadata(agent_id=agent_id, name=agent_id, version="1", description="test",
        capabilities=tuple(caps), required_permissions=tuple(perms), health="healthy"), fn)


def test_dynamic_registration_and_discovery_without_router_changes():
    registry = AgentRegistry()
    async def run(request, context): return AgentOutput(agent_id="meal", status="ok", result={"value": 1})
    registry.register(7, agent("meal", ["programme-monitoring"], run))
    assert registry.discover(7, {"programme-monitoring"})[0].metadata.agent_id == "meal"


def test_plan_rejects_cycles():
    plan = ExecutionPlan(tasks=[Task(task_id="a", agent_id="x", objective="a", dependencies=("b",)), Task(task_id="b", agent_id="x", objective="b", dependencies=("a",))])
    with pytest.raises(ValueError, match="circular"):
        plan.validate_graph()


def test_parallel_and_sequential_execution():
    registry = AgentRegistry(); calls=[]
    async def run(request, context):
        calls.append(request.objective)
        return AgentOutput(agent_id="x", status="ok", result=request.objective)
    registry.register(7, agent("x", ["test"], run))
    plan = ExecutionPlan(tasks=[Task(task_id="a", agent_id="x", objective="a"), Task(task_id="b", agent_id="x", objective="b"), Task(task_id="c", agent_id="x", objective="c", dependencies=("a", "b"))])
    result = asyncio.run(MotherExecutor(registry).execute(7, plan, ctx()))
    assert set(result) == {"a", "b", "c"}; assert calls[-1] == "c"


def test_disabled_agent_is_not_executed():
    registry = AgentRegistry()
    async def run(request, context): return AgentOutput(agent_id="x", status="ok")
    registry.register(7, RegisteredAgent(AgentMetadata(agent_id="x", name="x", version="1", description="x", administrative_state="disabled"), run))
    with pytest.raises(RuntimeError, match="disabled"):
        asyncio.run(MotherExecutor(registry).execute(7, ExecutionPlan(tasks=[Task(task_id="x", agent_id="x", objective="x")]), ctx()))
