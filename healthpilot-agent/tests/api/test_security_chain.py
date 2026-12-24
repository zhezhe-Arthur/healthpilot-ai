"""完整认证依赖链：真实RS256与Redis，业务执行替身；不调用模型。"""
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import Mock
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError

from app.api import chat
from app.config import settings
from app.infrastructure import service_auth as auth, replay_protection as replay, thread_ownership as ownership, rate_limiter as rl
from app.runtime import RuntimeResult
from tests.shared.redis_fixtures import redis_case
from tests.shared.api_fixtures import chat_test_app, memory_ownership_repository
from app.infrastructure.thread_ownership_repository import ThreadOwnershipStorageError


@pytest.fixture
def security_chain(monkeypatch, redis_case):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(auth, "load_public_key", lambda: key.public_key())
    monkeypatch.setattr(settings, "service_jwt_max_ttl", 30)
    monkeypatch.setattr(settings, "service_jwt_leeway", 3)
    monkeypatch.setattr(replay, "get_redis_client", lambda: redis_case.client)
    repository = memory_ownership_repository()
    execute = Mock(side_effect=lambda message, *, thread_id, health_agent, registry, business_context: RuntimeResult(
        status="READY", thread_id=thread_id, data=message))
    monkeypatch.setattr(chat, "run_request", execute)
    client = TestClient(chat_test_app(repository))  # 生命周期由独立用例验证
    def token(user=10086, **overrides):
        now = int(time.time())
        payload = dict(iss=settings.service_jwt_issuer, aud=[settings.service_jwt_audience], sub=str(user),
                       token_type="service", iat=now, exp=now+30, jti=str(uuid4()))
        payload.update(overrides)
        return jwt.encode(payload, key, algorithm="RS256")
    def post(user=10086, thread=None, signed=None, *, transport=client, **fields):
        return transport.post("/api/v1/agent/chat", headers={"Authorization": "Bearer " + (signed or token(user))},
                              json={"message": "虚构测试", "thread_id": thread, **fields})
    yield token, post, execute, redis_case, repository
    client.close()


@pytest.mark.redis
def test_full_chain_identity_replay_quota_ownership_and_restart(security_chain):
    token, post, execute, case, repository = security_chain
    signed = token()
    first = post(signed=signed)
    assert first.status_code == 200
    thread = first.json()["thread_id"]
    assert post(signed=signed).status_code == 401
    assert post(user=10087, thread=thread).status_code == 403
    assert post(thread=str(uuid4())).status_code == 403
    assert post(thread=thread).status_code == 200
    assert execute.call_count == 2
    assert case.client.zcard(rl.build_cache_key("rate_limit", "chat", 10086)) == 3
    assert case.client.zcard(rl.build_cache_key("rate_limit", "chat", "global")) == 4
    # 新应用复用持久化归属边界，原用户仍有权访问，其他用户及未知会话仍被拒绝。
    restarted = TestClient(chat_test_app(repository))
    try:
        assert post(user=10087, thread=thread, transport=restarted).status_code == 403
        assert post(thread=str(uuid4()), transport=restarted).status_code == 403
        assert post(thread=thread, transport=restarted).status_code == 200
        assert execute.call_count == 3
    finally:
        restarted.close()


@pytest.mark.redis
@pytest.mark.parametrize("count", [10, 40, 100])
def test_concurrent_same_jwt_exactly_one_runtime(security_chain, monkeypatch, count):
    token, post, execute, case, _ = security_chain
    signed, barrier = token(), Barrier(count)
    def call(_):
        barrier.wait(timeout=10)
        return post(signed=signed).status_code
    with ThreadPoolExecutor(max_workers=count) as pool:
        statuses = list(pool.map(call, range(count)))
    assert statuses.count(200) == 1
    assert statuses.count(401) == count - 1
    assert execute.call_count == 1
    claims = jwt.decode(signed, options={"verify_signature": False})
    context = auth.authenticate_service_jwt(signed)
    assert 0 < case.client.ttl(replay.build_replay_key(context)) <= 33
    assert case.client.zcard(rl.build_cache_key("rate_limit", "chat", "global")) == 1


@pytest.mark.redis
@pytest.mark.parametrize("count", [10, 40, 100])
@pytest.mark.parametrize("same_user", [True, False])
def test_concurrent_fresh_jwts_user_and_global_limits(security_chain, monkeypatch, count, same_user):
    token, post, execute, case, _ = security_chain
    monkeypatch.setattr(settings, "rate_limit_chat_max_requests", 3)
    monkeypatch.setattr(settings, "rate_limit_global_max_requests", 5)
    signed = [token(10086 if same_user else 20000+i) for i in range(count)]
    barrier = Barrier(count)
    def call(i):
        barrier.wait(timeout=10)
        return post(signed=signed[i])
    with ThreadPoolExecutor(max_workers=count) as pool:
        responses = list(pool.map(call, range(count)))
    allowed = 3 if same_user else 5
    assert sum(r.status_code == 200 for r in responses) == allowed
    assert sum(r.status_code == 429 for r in responses) == count - allowed
    assert execute.call_count == allowed
    assert case.client.zcard(rl.build_cache_key("rate_limit", "chat", "global")) == allowed
    for r in responses:
        if r.status_code == 429:
            assert int(r.headers["Retry-After"]) == r.json()["retry_after"] > 0


@pytest.mark.redis
@pytest.mark.parametrize("component,code", [(replay, "SERVICE_AUTH_UNAVAILABLE"), (rl, "RATE_LIMITER_UNAVAILABLE"), (ownership, "THREAD_OWNERSHIP_UNAVAILABLE")])
def test_each_dependency_boundary_fails_closed(security_chain, monkeypatch, component, code):
    _, post, execute, _, repository = security_chain
    if component is ownership:
        repository.create.side_effect = ThreadOwnershipStorageError("private internal failure")
    else:
        monkeypatch.setattr(component, "get_redis_client", Mock(side_effect=ConnectionError("private internal failure")))
    response = post()
    assert response.status_code == 503
    assert response.json()["code"] == code
    assert "private internal" not in response.text
    execute.assert_not_called()


@pytest.mark.redis
@pytest.mark.parametrize("claims", [{"iss": "wrong"}, {"aud": "wrong"}, {"exp": 1, "iat": 0}, {"jti": "invalid"}, {"sub": "-1"}, {"token_type": "access"}])
def test_invalid_signed_claims_stop_before_redis_runtime(security_chain, claims):
    token, post, execute, case, _ = security_chain
    assert post(signed=token(**claims)).status_code == 401
    assert list(case.client.scan_iter(match=case.prefix + ":*")) == []
    execute.assert_not_called()
