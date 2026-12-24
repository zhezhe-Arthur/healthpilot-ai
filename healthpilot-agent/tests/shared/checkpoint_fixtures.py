"""仅供 Mock Agent 业务单元测试显式使用，不替代真实会话集成测试。"""
from unittest.mock import Mock

import pytest

from app import runtime
from app.memory.checkpointer import build_thread_config


@pytest.fixture
def mock_checkpoint(monkeypatch):
    prepare = Mock(side_effect=lambda agent, thread_id, **kwargs: build_thread_config(thread_id))
    commit = Mock()
    # Mock Agent 没有执行图事件；仅在显式启用的单元测试中隔离该状态边界。
    def invoke(agent, state, *, config, context=None):
        kwargs = {"config": config}
        if context is not None:
            kwargs["context"] = context
        return agent.invoke(state, **kwargs), {"config": config}

    monkeypatch.setattr(runtime, "prepare_safe_execution", prepare)
    monkeypatch.setattr(runtime, "invoke_checkpointed_agent", invoke)
    monkeypatch.setattr(runtime, "commit_agent_checkpoint", commit)
    return prepare, commit
