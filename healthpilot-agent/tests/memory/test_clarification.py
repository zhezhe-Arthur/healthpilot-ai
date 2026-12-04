from dataclasses import FrozenInstanceError
from unittest.mock import Mock

import pytest

from app import runtime
from app.memory.clarification import PendingClarification
from app.memory.context_loader import ContextMessage, limit_context_messages
from app.memory import context_guard
from app.memory.safe_checkpoint import SafeCheckpointRegistry


def pending(checkpoint_id=None):
    return PendingClarification(
        messages=(("user", "我想了解一下"), ("assistant", "你想咨询作息还是饮食？")),
        checkpoint_id=checkpoint_id,
    )


def test_clarifications_are_immutable_and_isolated_by_registry_and_thread():
    first, second = SafeCheckpointRegistry(), SafeCheckpointRegistry()
    saved = pending()
    first.clarifications.save(" shared-thread ", saved)
    assert first.clarifications.get("shared-thread") == saved
    assert first.clarifications.get("other-thread") is None
    assert second.clarifications.get("shared-thread") is None
    assert first.get("shared-thread") is None
    with pytest.raises(FrozenInstanceError):
        saved.messages = ()


@pytest.mark.parametrize("action", ["commit", "remove"])
def test_checkpoint_change_clears_independent_clarification(action):
    registry = SafeCheckpointRegistry()
    registry.clarifications.save("thread", pending())
    if action == "commit":
        registry.commit("thread", "new-safe")
    else:
        registry.remove("thread")
    assert registry.clarifications.get("thread") is None


def test_old_branch_clarification_is_not_used_after_checkpoint_changes():
    registry = SafeCheckpointRegistry()
    registry.commit("thread", "new-safe")
    registry.clarifications.save("thread", pending("old-safe"))
    assert runtime._clarification_history("thread", registry) == []
    assert registry.clarifications.get("thread") is None


def test_clarification_cleanup_failure_does_not_advance_checkpoint(monkeypatch):
    registry = SafeCheckpointRegistry()
    old = registry.commit("thread", "old-safe")
    registry.clarifications.save("thread", pending("old-safe"))
    monkeypatch.setattr(registry.clarifications, "remove", Mock(side_effect=RuntimeError("清理失败")))
    with pytest.raises(RuntimeError):
        registry.commit("thread", "new-safe")
    assert registry.get("thread") == old
    assert registry.clarifications.get("thread") == pending("old-safe")


@pytest.mark.parametrize("length", [10, 1500])
def test_merged_clarification_respects_existing_history_limits(length):
    source = [ContextMessage(role="user", content=f"{i}:" + "测" * length) for i in range(12)]
    bounded = limit_context_messages(source)
    assert len(bounded) <= 6
    assert all(len(m.content) <= 1000 for m in bounded)
    assert sum(len(m.content) for m in bounded) <= 3000
    assert bounded[-1].content.startswith("11:")
    assert len(source) == 12 and len(source[-1].content) == length + 3


def test_context_review_cache_requires_identical_input_and_history(monkeypatch):
    review = Mock()
    monkeypatch.setattr(context_guard, "require_input_pass", review)
    history = [ContextMessage(role="user", content="虚构的作息问题")]
    with context_guard._context_review_scope():
        context_guard.require_context_pass("是的", history)
        context_guard.require_context_pass("是的", history)
        assert review.call_count == 1
        context_guard.require_context_pass("第一个", history)
        history.append(ContextMessage(role="assistant", content="请进一步说明"))
        context_guard.require_context_pass("第一个", history)
        assert review.call_count == 3
    assert context_guard._approved_contexts.get() is None
    with context_guard._context_review_scope():
        context_guard.require_context_pass("第一个", history)
    assert review.call_count == 4


def test_failed_context_review_is_never_cached(monkeypatch):
    review = Mock(side_effect=[RuntimeError("审查失败"), None])
    monkeypatch.setattr(context_guard, "require_input_pass", review)
    history = [ContextMessage(role="user", content="虚构的作息问题")]
    with context_guard._context_review_scope():
        with pytest.raises(RuntimeError):
            context_guard.require_context_pass("是的", history)
        context_guard.require_context_pass("是的", history)
    assert review.call_count == 2
    assert context_guard._approved_contexts.get() is None
