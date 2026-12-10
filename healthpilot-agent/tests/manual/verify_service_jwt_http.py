"""验证现有本机Python进程的Service JWT边界；只访问不存在会话，不执行模型。

只读使用指定开发私钥；令牌只在进程内生成和发送，报告仅包含HTTP状态。
"""
import argparse
import json
import time
from pathlib import Path
from uuid import uuid4

import httpx
import jwt
from cryptography.hazmat.primitives import serialization

from app.config import settings


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--private-key", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--epoch-test", action="store_true")
    args = parser.parse_args()
    key = serialization.load_pem_private_key(Path(args.private_key).read_bytes(), password=None)
    now = int(time.time())
    base = dict(iss=settings.service_jwt_issuer, aud=[settings.service_jwt_audience],
                sub="9223372036854775000", token_type="service", iat=now, exp=now+30)
    cases = [
        ("expired", {"iat": now-60, "exp": now-30}, 401),
        ("wrong_issuer", {"iss": "isolated-invalid-issuer"}, 401),
        ("wrong_audience", {"aud": ["isolated-invalid-audience"]}, 401),
        ("overlong_lifetime", {"exp": now+60}, 401),
        ("valid_but_unknown_thread", {}, 403),
    ]
    rows = []
    with httpx.Client(timeout=10, trust_env=False) as client:
        last = None
        for name, changes, expected in cases:
            claims = dict(base, jti=str(uuid4()))
            claims.update(changes)
            signed = jwt.encode(claims, key, algorithm="RS256")
            response = client.post("http://127.0.0.1:8000/api/v1/agent/chat",
                headers={"Authorization": "Bearer " + signed}, json={"message": "虚构认证验收", "thread_id": str(uuid4())})
            rows.append(dict(name=name, expected=expected, actual=response.status_code,
                             code=response.json().get("code")))
            last = signed
        response = client.post("http://127.0.0.1:8000/api/v1/agent/chat",
            headers={"Authorization": "Bearer " + last}, json={"message": "虚构认证验收", "thread_id": str(uuid4())})
        rows.append(dict(name="repeated_jwt", expected=401, actual=response.status_code, code=response.json().get("code")))
        if args.epoch_test:
            from redis import Redis
            from redis.backoff import NoBackoff
            from redis.retry import Retry
            from app.infrastructure.thread_ownership import build_thread_owner_key
            redis = Redis.from_url(settings.redis_url, decode_responses=True,
                socket_connect_timeout=2, socket_timeout=2, retry=Retry(NoBackoff(), 0))
            try:
                for label, value in [("legacy_owner", base["sub"]), ("old_epoch_owner", base["sub"] + ":" + uuid4().hex)]:
                    # 只创建本例随机UUID的合成归属，NX防覆盖、60秒TTL，不涉及真实用户。
                    thread = str(uuid4())
                    owner_key = build_thread_owner_key(thread)
                    assert redis.set(owner_key, value, nx=True, ex=60) is True
                    try:
                        current = int(time.time())
                        signed = jwt.encode(dict(base, iat=current, exp=current+30, jti=str(uuid4())), key, algorithm="RS256")
                        response = client.post("http://127.0.0.1:8000/api/v1/agent/chat",
                            headers={"Authorization": "Bearer " + signed}, json={"message": "虚构认证验收", "thread_id": thread})
                        rows.append(dict(name=label, expected=403, actual=response.status_code, code=response.json().get("code")))
                    finally:
                        redis.delete(owner_key)
            finally:
                redis.close()
    report = {"runtime_expected_calls": 0, "identity": "synthetic service claim; unknown sessions only", "cases": rows}
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for row in rows:
        print(json.dumps(row), flush=True)
    assert all(row["expected"] == row["actual"] for row in rows)


if __name__ == "__main__":
    main()
