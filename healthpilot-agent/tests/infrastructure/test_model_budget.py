"""用本地替身验证联调脚本的计数和截断，不触网。"""
from unittest.mock import Mock

import httpx
import pytest

from tests.manual.model_budget import ModelBudget, httpx2


def test_joint_sdk_budget_blocks_before_network(monkeypatch):
    clients = [httpx.Client] + ([httpx2.Client] if httpx2 else [])
    sent = Mock()
    for client in clients:
        monkeypatch.setattr(client, "send", sent)
    budget = ModelBudget(2)
    events = []
    budget.install(events.append, {"/profile": "profile"})
    clients[0].send(None, httpx.Request("GET", "http://localhost/profile"))
    budget.generation()
    clients[0].send(None, httpx.Request("POST", "https://api.deepseek.com/chat/completions"))
    sdk = httpx2 or httpx
    sdk.Client.send(None, sdk.Request("POST", "https://api.deepseek.com/chat/completions"))
    with pytest.raises(RuntimeError, match="request budget"):
        clients[0].send(None, httpx.Request("POST", "https://api.deepseek.com/chat/completions"))
    with pytest.raises(RuntimeError, match="request budget"):
        sdk.Client.send(None, sdk.Request("POST", "https://api.deepseek.com/chat/completions"))
    assert sent.call_count == 3
    assert events == ["profile", "deepseek", "deepseek"]
    budget.generation()
    with pytest.raises(RuntimeError, match="generation budget"):
        budget.generation()
