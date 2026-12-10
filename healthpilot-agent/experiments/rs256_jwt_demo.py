
from pathlib import Path
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt


KEY_DIR = Path(
    "D:/AI/healthpilot-secrets"
)


# ==========================================
# 1. 模拟 Java 签发服务 JWT
# ==========================================

def generate_token(user_id: int) -> str:

    private_key = (
        KEY_DIR / "java-service-private.pem"
    ).read_bytes()

    now = datetime.now(timezone.utc)

    payload = {

        # JWT 签发方
        "iss": "healthpilot-java",

        # JWT 接收方
        "aud": "healthpilot-agent",

        # 用户身份
        "sub": str(user_id),

        # 区分用户令牌与服务令牌
        "token_type": "service",

        # 签发时间
        "iat": now,

        # 60秒后过期
        "exp": now + timedelta(seconds=60),

        # 令牌唯一标识
        "jti": uuid4().hex,
    }

    # 使用 RSA 私钥签名
    return jwt.encode(
        payload,
        private_key,
        algorithm="RS256",
    )


# ==========================================
# 2. 模拟 Python Agent 验证 JWT
# ==========================================

def verify_token(token: str) -> dict:

    public_key = (
        KEY_DIR / "java-service-public.pem"
    ).read_bytes()

    # 使用 RSA 公钥验签
    payload = jwt.decode(
        token,
        public_key,

        # 明确限制允许使用的签名算法
        algorithms=["RS256"],

        # 验证签发方
        issuer="healthpilot-java",

        # 验证接收方
        audience="healthpilot-agent",

        # 要求必要字段必须存在
        options={
            "require": [
                "iss",
                "aud",
                "sub",
                "token_type",
                "iat",
                "exp",
                "jti",
            ],
        },
    )

    if payload["token_type"] != "service":

        raise jwt.InvalidTokenError(
            "令牌类型不合法"
        )

    return payload


# ==========================================
# 3. 执行实验
# ==========================================

def main():

    # 模拟 Java 签发用户10086的服务 JWT
    token = generate_token(10086)

    print("JWT 签发成功")

    print("JWT Header：")

    print(jwt.get_unverified_header(token))

    # 模拟 Python 验签
    payload = verify_token(token)

    print("JWT 验证成功")

    print("Payload：")

    for key, value in payload.items():

        print(f"{key}: {value}")

    print("可信用户 ID：", payload["sub"])

    assert payload["sub"] == "10086"

    print("RS256 JWT 实验通过")


if __name__ == "__main__":

    main()
