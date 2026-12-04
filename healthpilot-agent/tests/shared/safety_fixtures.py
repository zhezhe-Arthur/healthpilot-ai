"""Mock Agent 单元测试显式隔离外部输入审查，不用于真实会话集成。"""
from unittest.mock import Mock

import pytest

from app import runtime


@pytest.fixture
def mock_input_review(monkeypatch):
    review = Mock()
    monkeypatch.setattr(runtime, "require_input_pass", review)
    return review
