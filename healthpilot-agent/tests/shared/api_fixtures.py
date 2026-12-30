"""旧 Adapter/容量单元测试显式隔离认证边界；安全集成测试不得使用。"""
from contextlib import contextmanager
from threading import Lock
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from app.api.dependencies import require_service_auth
from app.infrastructure.service_auth import AuthenticatedContext
from app.main import create_app
from app.infrastructure.thread_ownership_repository import ThreadOwnershipRepository
from app.memory.safe_checkpoint import SafeCheckpointRegistry

TEST_THREAD = "11111111-1111-4111-8111-111111111111"


def authenticated_test_app():
    app = chat_test_app()
    app.dependency_overrides[require_service_auth] = lambda: AuthenticatedContext(
        "test-java", 10086, "test-jti", 0, 30
    )
    return app


def memory_ownership_repository():
    owners = {}
    lock = Lock()

    def create(*, thread_id, user_id):
        with lock:
            if thread_id in owners:
                return False
            owners[thread_id] = user_id
            return True

    def is_owner(*, thread_id, user_id):
        with lock:
            return owners.get(thread_id) == user_id

    repository = Mock(spec=ThreadOwnershipRepository)
    repository.create.side_effect = create
    repository.is_owner.side_effect = is_owner
    return repository


def chat_test_app(repository=None):
    """无 Lifespan 的 API 测试显式提供启动后的依赖，不覆盖认证。"""
    app = create_app()
    app.state.health_agent = Mock()
    app.state.safe_checkpoint_registry = SafeCheckpointRegistry()
    app.state.thread_ownership_repository = (
        repository if repository is not None else memory_ownership_repository()
    )
    return app


@pytest.fixture
def lifespan_resources(monkeypatch):
    from app import main

    events = []
    engine = object()
    state_repository = Mock()
    owner_repository = memory_ownership_repository()
    environment = object()

    @contextmanager
    def checkpointer_resource():
        try:
            yield SimpleNamespace(checkpointer=InMemorySaver(), engine=engine)
        finally:
            events.append("checkpointer")

    @contextmanager
    def environment_resource():
        try:
            yield environment
        finally:
            events.append("environment")

    monkeypatch.setattr(main, "open_persistent_checkpointer", checkpointer_resource)
    monkeypatch.setattr(main, "open_environment_service", environment_resource)
    safe_factory = Mock(return_value=state_repository)
    owner_factory = Mock(return_value=owner_repository)
    agent_factory = Mock(wraps=main.create_health_agent)
    pending_factory = Mock()
    pending_factory.return_value.get.return_value = None
    monkeypatch.setattr(main, "SafeCheckpointRepository", safe_factory)
    monkeypatch.setattr(main, "ThreadOwnershipRepository", owner_factory)
    monkeypatch.setattr(main, "create_health_agent", agent_factory)
    monkeypatch.setattr(main, "PendingInterruptRepository", pending_factory)
    return SimpleNamespace(events=events, engine=engine, environment=environment,
                           safe_factory=safe_factory, owner_factory=owner_factory,
                           agent_factory=agent_factory, pending_factory=pending_factory)


@pytest.fixture
def owned_thread_stub(monkeypatch):
    from app.api import chat
    owner = Mock(side_effect=lambda *, user_id, thread_id, repository: thread_id or TEST_THREAD)
    monkeypatch.setattr(chat, "resolve_owned_thread", owner)
    return owner


@pytest.fixture
def public_key_lifecycle(monkeypatch):
    """线程池/Redis生命周期测试隔离密钥IO；验签测试使用独立RSA密钥。"""
    from app import main
    load = Mock()
    monkeypatch.setattr(main, "load_public_key", load)
    return load
