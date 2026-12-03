"""安全提交必须有本次执行事件及对应的完整物理快照。"""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from langchain.agents import create_agent
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langgraph.checkpoint.memory import InMemorySaver

from app.memory.checkpointer import build_thread_config
from app.memory.safe_checkpoint import (
    SafeCheckpointRegistry, commit_agent_checkpoint, invoke_checkpointed_agent,
)


@pytest.fixture
def execution():
    agent = create_agent(
        FakeListChatModel(responses=["虚构测试回复"]), tools=[], checkpointer=InMemorySaver(),
    )
    config = build_thread_config("execution-test")
    state = {"messages": [{"role": "user", "content": "虚构睡眠咨询"}]}
    events = agent.invoke(state, config=config, stream_mode=["values", "checkpoints"])
    return agent, config, state, events


@pytest.mark.parametrize("failure", [
    "missing_checkpoint", "unfinished", "pending_tasks", "different_values",
    "wrong_thread", "wrong_namespace", "missing_id", "old_checkpoint",
])
def test_invoke_requires_current_completed_checkpoint(execution, failure):
    _, config, state, events = execution
    events = deepcopy(events)
    checkpoint = next(value for mode, value in reversed(events) if mode == "checkpoints")
    if failure == "missing_checkpoint":
        events = [(mode, value) for mode, value in events if mode != "checkpoints"]
    elif failure == "unfinished":
        checkpoint["next"] = ["model"]
    elif failure == "pending_tasks":
        checkpoint["tasks"] = [{"name": "model"}]
    elif failure == "different_values":
        checkpoint["values"] = {"messages": []}
    elif failure == "wrong_thread":
        checkpoint["config"]["configurable"]["thread_id"] = "another-thread"
    elif failure == "wrong_namespace":
        checkpoint["config"]["configurable"]["checkpoint_ns"] = "another-namespace"
    elif failure == "missing_id":
        checkpoint["config"]["configurable"].pop("checkpoint_id")
    elif failure == "old_checkpoint":
        config["configurable"]["checkpoint_id"] = checkpoint["config"]["configurable"]["checkpoint_id"]
    agent = Mock()
    agent.invoke.return_value = events
    with pytest.raises(RuntimeError):
        invoke_checkpointed_agent(agent, state, config=config)
    agent.get_state.assert_not_called()


@pytest.mark.parametrize("failure", ["id", "thread", "namespace", "values", "next", "tasks"])
def test_commit_rejects_snapshot_mismatch_without_advancing_pointer(execution, failure):
    real_agent, _, _, events = execution
    checkpoint = next(value for mode, value in reversed(events) if mode == "checkpoints")
    snapshot = real_agent.get_state(checkpoint["config"])
    changed_config = deepcopy(snapshot.config)
    if failure in {"id", "thread", "namespace"}:
        key = {"id": "checkpoint_id", "thread": "thread_id", "namespace": "checkpoint_ns"}[failure]
        changed_config["configurable"][key] = "different"
    mismatched = SimpleNamespace(
        config=changed_config,
        values={"messages": []} if failure == "values" else snapshot.values,
        next=("model",) if failure == "next" else (),
        tasks=("pending",) if failure == "tasks" else (),
    )
    agent = Mock()
    agent.get_state.return_value = mismatched
    registry = SafeCheckpointRegistry()
    previous = registry.commit("execution-test", "previous-safe-id")
    with pytest.raises(RuntimeError):
        commit_agent_checkpoint(agent, "execution-test", checkpoint=checkpoint, registry=registry)
    agent.get_state.assert_called_once_with(checkpoint["config"])
    assert registry.get("execution-test") == previous


def test_commit_refuses_checkpoint_for_another_session(execution):
    agent, _, _, events = execution
    checkpoint = next(value for mode, value in reversed(events) if mode == "checkpoints")
    registry = SafeCheckpointRegistry()
    with pytest.raises(RuntimeError):
        commit_agent_checkpoint(agent, "wrong-thread", checkpoint=checkpoint, registry=registry)
    assert not registry.exists("execution-test")
    assert not registry.exists("wrong-thread")
