"""旧 Adapter/容量单元测试显式隔离认证边界；安全集成测试不得使用。"""
from unittest.mock import Mock

import pytest

from app.api.dependencies import require_service_auth
from app.infrastructure.service_auth import AuthenticatedContext
from app.main import create_app

TEST_THREAD = "11111111-1111-4111-8111-111111111111"


def authenticated_test_app():
    app = create_app()
    app.dependency_overrides[require_service_auth] = lambda: AuthenticatedContext(
        "test-java", 10086, "test-jti", 0, 30
    )
    return app


@pytest.fixture
def owned_thread_stub(monkeypatch):
    from app.api import chat
    owner = Mock(side_effect=lambda user_id, thread_id: thread_id or TEST_THREAD)
    monkeypatch.setattr(chat, "resolve_owned_thread", owner)
    return owner


@pytest.fixture
def public_key_lifecycle(monkeypatch):
    """线程池/Redis生命周期测试隔离密钥IO；验签测试使用独立RSA密钥。"""
    from app import main
    load = Mock()
    monkeypatch.setattr(main, "load_public_key", load)
    return load
