
from dataclasses import FrozenInstanceError
from datetime import datetime, timezone
from uuid import uuid4

import jwt
import pytest

from cryptography.hazmat.primitives import (
    serialization,
)

from cryptography.hazmat.primitives.asymmetric import (
    rsa,
)

from fastapi.testclient import TestClient

from app.main import app

from app.api import (
    dependencies as deps,
)

from app.api import chat as chat_module

from app.infrastructure.rate_limiter import (
    RateLimitResult,
    RateLimitExceededError,
    RateLimiterUnavailableError,
)

from app.runtime import RuntimeResult

from app.infrastructure import service_auth as auth
from unittest.mock import Mock

from redis.exceptions import ConnectionError

from app.infrastructure import (
    replay_protection as replay,
)

# ==========================================
# 一、公共测试环境
# ==========================================

@pytest.fixture(scope="module")
def rsa_keys():

    # 生成独立测试RSA密钥
    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )

    return (
        private_key,
        private_key.public_key(),
    )


@pytest.fixture(autouse=True)
def auth_config(
    monkeypatch,
    tmp_path,
    rsa_keys,
):

    _, public_key = rsa_keys

    public_path = tmp_path / "public.pem"

    # 将测试公钥保存到临时文件
    public_path.write_bytes(
        public_key.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=(
                serialization.PublicFormat
                .SubjectPublicKeyInfo
            ),
        )
    )

    monkeypatch.setattr(
        auth.settings,
        "service_jwt_public_key_path",
        str(public_path),
    )

    monkeypatch.setattr(
        auth.settings,
        "service_jwt_issuer",
        "healthpilot-java",
    )

    monkeypatch.setattr(
        auth.settings,
        "service_jwt_audience",
        "healthpilot-agent",
    )

    monkeypatch.setattr(
        auth.settings,
        "service_jwt_max_ttl",
        60,
    )

    # 测试时关闭时间容差
    monkeypatch.setattr(
        auth.settings,
        "service_jwt_leeway",
        0,
    )

    # 清除上一个测试的公钥缓存
    auth.load_public_key.cache_clear()

    yield

    # 避免影响其他测试
    auth.load_public_key.cache_clear()


# ==========================================
# 二、公共JWT签发函数
# ==========================================

@pytest.fixture
def issue_token(rsa_keys):

    private_key, _ = rsa_keys

    def generate(
        overrides=None,
        remove=None,
        signing_key=None,
        algorithm="RS256",
    ):

        now = int(
            datetime.now(timezone.utc)
            .timestamp()
        )

        payload = {
            "iss": "healthpilot-java",
            "aud": ["healthpilot-agent"],
            "sub": "10086",
            "token_type": "service",
            "iat": now,
            "exp": now + 60,
            "jti": str(uuid4()),
        }

        # 覆盖指定字段
        if overrides:
            payload.update(overrides)

        # 删除指定字段
        if remove:

            for field in remove:
                payload.pop(field, None)

        key = (
            private_key
            if signing_key is None
            else signing_key
        )

        return jwt.encode(
            payload,
            key,
            algorithm=algorithm,
        )

    return generate


# ==========================================
# 三、正常认证
# ==========================================

def test_valid_service_jwt(issue_token):

    token = issue_token()

    context = auth.authenticate_service_jwt(
        token
    )

    assert context.service_name == (
        "healthpilot-java"
    )

    assert context.user_id == 10086

    assert type(context.user_id) is int

    assert context.jti

    assert (
        context.expires_at
        - context.issued_at
    ) == 60


# ==========================================
# 四、公钥加载与缓存
# ==========================================

def test_public_key_cached():

    first = auth.load_public_key()

    second = auth.load_public_key()

    # 验证复用了同一个公钥对象
    assert first is second


def test_public_key_missing(
    monkeypatch,
    tmp_path,
):

    monkeypatch.setattr(
        auth.settings,
        "service_jwt_public_key_path",
        str(tmp_path / "missing.pem"),
    )

    auth.load_public_key.cache_clear()

    with pytest.raises(
        auth.ServiceAuthConfigurationError
    ):

        auth.load_public_key()


# ==========================================
# 五、JWT签名验证
# ==========================================

def test_wrong_signature(issue_token):

    wrong_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )

    token = issue_token(
        signing_key=wrong_key
    )

    with pytest.raises(
        auth.ServiceAuthenticationError
    ):

        auth.authenticate_service_jwt(token)


def test_wrong_algorithm(issue_token):

    token = issue_token(
        signing_key="a" * 32,
        algorithm="HS256",
    )

    with pytest.raises(
        auth.ServiceAuthenticationError
    ):

        auth.authenticate_service_jwt(token)


# ==========================================
# 六、JWT声明校验
# ==========================================

@pytest.mark.parametrize(
    "overrides",
    [
        {"iss": "unknown-server"},
        {"aud": "unknown-agent"},
        {"token_type": "access"},
    ],
)
def test_invalid_claims(
    issue_token,
    overrides,
):

    token = issue_token(
        overrides=overrides
    )

    with pytest.raises(
        auth.ServiceAuthenticationError
    ):

        auth.authenticate_service_jwt(token)


@pytest.mark.parametrize(
    "field",
    [
        "iss",
        "aud",
        "sub",
        "token_type",
        "iat",
        "exp",
        "jti",
    ],
)
def test_missing_required_claim(
    issue_token,
    field,
):

    token = issue_token(
        remove=[field]
    )

    with pytest.raises(
        auth.ServiceAuthenticationError
    ):

        auth.authenticate_service_jwt(token)


# ==========================================
# 七、JWT时间校验
# ==========================================

def test_expired_token(issue_token):

    now = int(
        datetime.now(timezone.utc)
        .timestamp()
    )

    token = issue_token(
        overrides={
            "iat": now - 120,
            "exp": now - 60,
        }
    )

    with pytest.raises(
        auth.ServiceAuthenticationError
    ):

        auth.authenticate_service_jwt(token)


def test_token_ttl_too_long(issue_token):

    now = int(
        datetime.now(timezone.utc)
        .timestamp()
    )

    token = issue_token(
        overrides={
            "iat": now,
            "exp": now + 3600,
        }
    )

    with pytest.raises(
        auth.ServiceAuthenticationError
    ):

        auth.authenticate_service_jwt(token)


def test_future_issued_at(issue_token):

    now = int(
        datetime.now(timezone.utc)
        .timestamp()
    )

    token = issue_token(
        overrides={
            "iat": now + 120,
            "exp": now + 180,
        }
    )

    with pytest.raises(
        auth.ServiceAuthenticationError
    ):

        auth.authenticate_service_jwt(token)


# ==========================================
# 八、用户身份校验
# ==========================================

@pytest.mark.parametrize(
    "user_id",
    [
        "",
        "0",
        "-1",
        "abc",
        "1.5",
        "9223372036854775808",
    ],
)
def test_invalid_user_id(
    issue_token,
    user_id,
):

    token = issue_token(
        overrides={
            "sub": user_id,
        }
    )

    with pytest.raises(
        auth.ServiceAuthenticationError
    ):

        auth.authenticate_service_jwt(token)


# ==========================================
# 九、JWT唯一标识校验
# ==========================================

@pytest.mark.parametrize(
    "jti",
    [
        "",
        "invalid-uuid",
        "123456",
    ],
)
def test_invalid_jti(
    issue_token,
    jti,
):

    token = issue_token(
        overrides={
            "jti": jti,
        }
    )

    with pytest.raises(
        auth.ServiceAuthenticationError
    ):

        auth.authenticate_service_jwt(token)


# ==========================================
# 十、认证上下文不可变
# ==========================================

def test_context_immutable(issue_token):

    context = auth.authenticate_service_jwt(
        issue_token()
    )

    with pytest.raises(
        FrozenInstanceError
    ):

        context.user_id = 10087


# ==========================================
# 十一、非法JWT基础校验
# ==========================================

@pytest.mark.parametrize(
    "token",
    [
        None,
        "",
        "invalid-token",
        "a" * 8193,
    ],
)
def test_invalid_token(token):

    with pytest.raises(
        auth.ServiceAuthenticationError
    ):

        auth.authenticate_service_jwt(token)


# ==========================================
# 十二、Redis防重放测试
# ==========================================

@pytest.fixture
def replay_context(issue_token):

    return auth.authenticate_service_jwt(
        issue_token()
    )


@pytest.fixture
def replay_redis(
    monkeypatch,
    replay_context,
):

    client = Mock()

    client.set.return_value = True

    monkeypatch.setattr(
        replay,
        "get_redis_client",
        lambda: client,
    )

    # 将当前时间固定在JWT签发时间
    # 避免测试受真实时间变化影响
    monkeypatch.setattr(
        replay.time,
        "time",
        lambda: replay_context.issued_at,
    )

    return client


# ==========================================
# 1. 防重放Key格式
# ==========================================

def test_replay_key(replay_context):

    key = replay.build_replay_key(
        replay_context
    )

    assert key == (
        f"{auth.settings.cache_key_prefix}"
        ":security:jwt_replay:"
        f"{replay_context.service_name}:"
        f"{replay_context.jti}"
    )


# ==========================================
# 2. 正确计算剩余TTL
# ==========================================

def test_replay_ttl(
    monkeypatch,
    replay_context,
):

    monkeypatch.setattr(
        auth.settings,
        "service_jwt_leeway",
        3,
    )

    monkeypatch.setattr(
        replay.time,
        "time",
        lambda: replay_context.issued_at + 30,
    )

    ttl = replay.calculate_replay_ttl(
        replay_context
    )

    assert ttl == 33


# ==========================================
# 3. TTL向上取整
# ==========================================

def test_replay_ttl_round_up(
    monkeypatch,
    replay_context,
):

    monkeypatch.setattr(
        replay.time,
        "time",
        lambda: replay_context.issued_at + 59.5,
    )

    ttl = replay.calculate_replay_ttl(
        replay_context
    )

    assert ttl == 1


# ==========================================
# 4. 已过期JWT禁止登记
# ==========================================

def test_replay_expired(
    monkeypatch,
    replay_context,
    replay_redis,
):

    monkeypatch.setattr(
        replay.time,
        "time",
        lambda: replay_context.expires_at + 1,
    )

    with pytest.raises(
        auth.ServiceAuthenticationError
    ):

        replay.consume_service_jwt(
            replay_context
        )

    replay_redis.set.assert_not_called()


# ==========================================
# 5. JWT首次使用成功
# ==========================================

def test_replay_first_use(
    replay_context,
    replay_redis,
):

    replay.consume_service_jwt(
        replay_context
    )

    replay_redis.set.assert_called_once_with(
        replay.build_replay_key(
            replay_context
        ),
        "1",
        nx=True,
        ex=60,
    )


# ==========================================
# 6. JWT重复使用时拒绝请求
# ==========================================

def test_replay_duplicate(
    replay_context,
    replay_redis,
):

    # 模拟Redis第一次写入成功，
    # 第二次由于NX条件返回None
    replay_redis.set.side_effect = [
        True,
        None,
    ]

    # 第一次请求通过
    replay.consume_service_jwt(
        replay_context
    )

    # 第二次请求被拒绝
    with pytest.raises(
        replay.ReplayAttackError
    ):

        replay.consume_service_jwt(
            replay_context
        )

    assert replay_redis.set.call_count == 2


# ==========================================
# 7. Redis故障时禁止请求通过
# ==========================================

def test_replay_redis_unavailable(
    replay_context,
    replay_redis,
):

    replay_redis.set.side_effect = (
        ConnectionError("Redis unavailable")
    )

    with pytest.raises(
        replay.ReplayProtectionUnavailableError
    ):

        replay.consume_service_jwt(
            replay_context
        )


# ==========================================
# 8. Redis异常响应时拒绝请求
# ==========================================

@pytest.mark.parametrize(
    "result",
    [
        "OK",
        1,
        False,
        "unexpected",
    ],
)
def test_replay_invalid_redis_result(
    replay_context,
    replay_redis,
    result,
):

    replay_redis.set.return_value = result

    with pytest.raises(
        replay.ReplayProtectionUnavailableError
    ):

        replay.consume_service_jwt(
            replay_context
        )


# ==========================================
# 9. 完整服务认证流程
# ==========================================

def test_authenticate_service_request(
    monkeypatch,
    issue_token,
):

    token = issue_token()

    consume_mock = Mock()

    monkeypatch.setattr(
        replay,
        "consume_service_jwt",
        consume_mock,
    )

    context = (
        replay.authenticate_service_request(
            token
        )
    )

    assert context.user_id == 10086

    consume_mock.assert_called_once_with(
        context
    )


# ==========================================
# 10. JWT验签失败时不访问Redis
# ==========================================

def test_invalid_jwt_does_not_access_redis(
    monkeypatch,
):

    redis_mock = Mock()

    monkeypatch.setattr(
        replay,
        "get_redis_client",
        redis_mock,
    )

    with pytest.raises(
        auth.ServiceAuthenticationError
    ):

        replay.authenticate_service_request(
            "invalid-token"
        )

    redis_mock.assert_not_called()

# ==========================================
# 十三、FastAPI认证依赖集成测试
# ==========================================


@pytest.fixture
def chat_security_mocks(monkeypatch):

    # ======================================
    # 1. 模拟Redis防重放
    # ======================================

    redis_client = Mock()

    redis_client.set.return_value = True

    monkeypatch.setattr(
        replay,
        "get_redis_client",
        lambda: redis_client,
    )

    # ======================================
    # 2. 模拟用户级与全局限流
    # ======================================

    rate_limit_mock = Mock()

    monkeypatch.setattr(
        deps,
        "enforce_chat_rate_limit",
        rate_limit_mock,
    )

    # ======================================
    # 3. 模拟会话归属校验
    # ======================================

    thread_mock = Mock(
        side_effect=lambda user_id, thread_id: (
            thread_id
            if thread_id is not None
            else str(uuid4())
        )
    )

    monkeypatch.setattr(
        chat_module,
        "resolve_owned_thread",
        thread_mock,
    )

    # ======================================
    # 4. 模拟Runtime
    # ======================================

    def fake_runtime(message, *, thread_id, business_context):

        return RuntimeResult(
            status="READY",
            data="你好",
            messages=[],
            memory_candidates=[],
            route=None,
            adjustment_target=None,

            # 返回真实传入的会话ID
            thread_id=thread_id,
        )

    runtime_mock = Mock(
        side_effect=fake_runtime,
    )

    monkeypatch.setattr(
        chat_module,
        "run_request",
        runtime_mock,
    )

    return (
        redis_client,
        rate_limit_mock,
        runtime_mock,
    )



@pytest.fixture
def chat_client():

    # 此处不启动Lifespan，
    # 独立测试HTTP接口安全依赖。
    client = TestClient(app)

    yield client

    client.close()


# ==========================================
# 1. 正常JWT请求
# ==========================================

def test_chat_valid_service_jwt(
    chat_client,
    chat_security_mocks,
    issue_token,
):

    redis_client, rate_limit, runtime = (
        chat_security_mocks
    )

    token = issue_token()

    response = chat_client.post(
        "/api/v1/agent/chat",

        headers={
            "Authorization": f"Bearer {token}",
        },

        json={
            "message": "你好",
            "thread_id": None,
        },
    )

    assert response.status_code == 200

    redis_client.set.assert_called_once()

    rate_limit.assert_called_once_with(
        10086
    )

    runtime.assert_called_once()


# ==========================================
# 2. 没有JWT时拒绝请求
# ==========================================

def test_chat_missing_service_jwt(
    chat_client,
    chat_security_mocks,
):

    redis_client, rate_limit, runtime = (
        chat_security_mocks
    )

    response = chat_client.post(
        "/api/v1/agent/chat",

        json={
            "message": "你好",
        },
    )

    assert response.status_code == 401

    assert response.json()["code"] == (
        "SERVICE_AUTH_FAILED"
    )

    redis_client.set.assert_not_called()

    rate_limit.assert_not_called()

    runtime.assert_not_called()


# ==========================================
# 3. JWT无效时拒绝请求
# ==========================================

def test_chat_invalid_service_jwt(
    chat_client,
    chat_security_mocks,
):

    redis_client, rate_limit, runtime = (
        chat_security_mocks
    )

    response = chat_client.post(
        "/api/v1/agent/chat",

        headers={
            "Authorization": "Bearer invalid-token",
        },

        json={
            "message": "你好",
        },
    )

    assert response.status_code == 401

    redis_client.set.assert_not_called()

    rate_limit.assert_not_called()

    runtime.assert_not_called()


# ==========================================
# 4. JWT重复使用时拒绝请求
# ==========================================

def test_chat_replayed_service_jwt(
    chat_client,
    chat_security_mocks,
    issue_token,
):

    redis_client, rate_limit, runtime = (
        chat_security_mocks
    )

    redis_client.set.side_effect = [
        True,
        None,
    ]

    token = issue_token()

    headers = {
        "Authorization": f"Bearer {token}",
    }

    body = {
        "message": "你好",
    }

    first = chat_client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json=body,
    )

    second = chat_client.post(
        "/api/v1/agent/chat",
        headers=headers,
        json=body,
    )

    assert first.status_code == 200

    assert second.status_code == 401

    # 只有第一次请求进入限流
    assert rate_limit.call_count == 1

    # 只有第一次请求进入Runtime
    assert runtime.call_count == 1


# ==========================================
# 5. 防重放服务不可用
# ==========================================

def test_chat_replay_service_unavailable(
    chat_client,
    chat_security_mocks,
    issue_token,
):

    redis_client, rate_limit, runtime = (
        chat_security_mocks
    )

    redis_client.set.side_effect = (
        ConnectionError("Redis unavailable")
    )

    token = issue_token()

    response = chat_client.post(
        "/api/v1/agent/chat",

        headers={
            "Authorization": f"Bearer {token}",
        },

        json={
            "message": "你好",
        },
    )

    assert response.status_code == 503

    assert response.json()["code"] == (
        "SERVICE_AUTH_UNAVAILABLE"
    )

    rate_limit.assert_not_called()

    runtime.assert_not_called()


# ==========================================
# 6. 用户级与全局限流拒绝请求
# ==========================================

@pytest.mark.parametrize(
    "scope",
    ["user", "global"],
)
def test_chat_authenticated_rate_limit(
    chat_client,
    chat_security_mocks,
    issue_token,
    scope,
):

    redis_client, rate_limit, runtime = (
        chat_security_mocks
    )

    rate_limit.side_effect = (
        RateLimitExceededError(
            scope=scope,

            result=RateLimitResult(
                allowed=False,
                limit=10,
                remaining=0,
                retry_after=15,
            ),
        )
    )

    token = issue_token()

    response = chat_client.post(
        "/api/v1/agent/chat",

        headers={
            "Authorization": f"Bearer {token}",
        },

        json={
            "message": "你好",
        },
    )

    assert response.status_code == 429

    assert response.json()["scope"] == scope

    assert response.headers["Retry-After"] == "15"

    redis_client.set.assert_called_once()

    runtime.assert_not_called()


# ==========================================
# 7. 限流Redis服务不可用
# ==========================================

def test_chat_rate_limit_unavailable(
    chat_client,
    chat_security_mocks,
    issue_token,
):

    redis_client, rate_limit, runtime = (
        chat_security_mocks
    )

    rate_limit.side_effect = (
        RateLimiterUnavailableError(
            "Redis unavailable"
        )
    )

    token = issue_token()

    response = chat_client.post(
        "/api/v1/agent/chat",

        headers={
            "Authorization": f"Bearer {token}",
        },

        json={
            "message": "你好",
        },
    )

    assert response.status_code == 503

    assert response.json()["code"] == (
        "RATE_LIMITER_UNAVAILABLE"
    )

    runtime.assert_not_called()


# ==========================================
# 8. 健康检查无需JWT认证
# ==========================================

def test_health_without_service_jwt(
    chat_client,
):

    response = chat_client.get(
        "/health"
    )

    assert response.status_code == 200

@pytest.mark.parametrize("invalid", [None, 1, [], "bad", "a.b.c.d", "a.b.!", "x" * 8200])
def test_explicit_bad_delegation(issue_token, invalid):
    with pytest.raises(auth.ServiceAuthenticationError):
        auth.authenticate_service_jwt(issue_token({"delegation_token": invalid}))


def signed_grant(rsa_keys, subject):
    now = int(datetime.now(timezone.utc).timestamp())
    return jwt.encode({
        "iss": "healthpilot-java", "aud": ["healthpilot-java-delegation"],
        "sub": subject, "sid": str(uuid4()), "token_type": "delegation",
        "delegate": "healthpilot-agent", "scope": "health-profile:read",
        "iat": now, "exp": now + 180, "jti": str(uuid4()),
    }, rsa_keys[0], algorithm="RS256")


def test_signed_outer_must_match_delegated_user(issue_token, rsa_keys):
    token = issue_token({"delegation_token": signed_grant(rsa_keys, "10087")})
    with pytest.raises(auth.ServiceAuthenticationError):
        auth.authenticate_service_jwt(token)


def test_delegation_is_bound_to_signed_payload_and_hidden(issue_token, rsa_keys):
    import base64
    import json

    delegation = signed_grant(rsa_keys, "10086")
    token = issue_token({"delegation_token": delegation})
    ctx = auth.authenticate_service_jwt(token)
    assert ctx.delegation_token == delegation and delegation not in repr(ctx)
    with pytest.raises(FrozenInstanceError):
        ctx.delegation_token = "other.test.only"
    header, payload, signature = token.split(".")
    claims = json.loads(base64.urlsafe_b64decode(payload + "=="))
    claims["delegation_token"] = "other.test.only"
    changed = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    with pytest.raises(auth.ServiceAuthenticationError):
        auth.authenticate_service_jwt(f"{header}.{changed}.{signature}")
    assert auth.authenticate_service_jwt(issue_token()).delegation_token is None


def test_exception_handlers_registered():

    from app.main import create_app

    from app.infrastructure.service_auth import (
        ServiceAuthenticationError,
        ServiceAuthConfigurationError,
    )

    from app.infrastructure.replay_protection import (
        ReplayProtectionUnavailableError,
    )

    from app.infrastructure.thread_ownership import (
        ThreadAccessDeniedError,
        ThreadOwnershipUnavailableError,
    )

    from app.infrastructure.rate_limiter import (
        RateLimitExceededError,
        RateLimiterUnavailableError,
    )

    application = create_app()

    expected_exceptions = [
        ServiceAuthenticationError,
        ServiceAuthConfigurationError,
        ReplayProtectionUnavailableError,
        ThreadAccessDeniedError,
        ThreadOwnershipUnavailableError,
        RateLimitExceededError,
        RateLimiterUnavailableError,
    ]

    for exception_type in expected_exceptions:

        assert (
            exception_type
            in application.exception_handlers
        )
