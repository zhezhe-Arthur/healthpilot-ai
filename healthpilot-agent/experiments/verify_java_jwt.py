
from pathlib import Path
from getpass import getpass

import jwt


# ==========================================
# 1. 服务JWT认证配置
# ==========================================

PUBLIC_KEY_PATH = Path(
    "D:/AI/healthpilot-secrets/java-service-public.pem"
)

ISSUER = "healthpilot-java"

AUDIENCE = "healthpilot-agent"

MAX_TTL = 60


# ==========================================
# 2. 验证Java签发的JWT
# ==========================================

def verify_java_token(token: str) -> dict:

    # 加载RSA公钥
    public_key = PUBLIC_KEY_PATH.read_bytes()

    # 验证JWT签名及基础声明
    payload = jwt.decode(
        token,
        public_key,

        # 只允许RS256签名算法
        algorithms=["RS256"],

        # 验证签发方
        issuer=ISSUER,

        # 验证接收方
        audience=AUDIENCE,

        # 必须包含以下字段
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

    # 校验服务令牌类型
    if payload["token_type"] != "service":

        raise jwt.InvalidTokenError(
            "不是合法的服务JWT"
        )

    # 校验时间字段类型
    iat = payload["iat"]
    exp = payload["exp"]

    if type(iat) is not int or type(exp) is not int:

        raise jwt.InvalidTokenError(
            "JWT时间字段不合法"
        )

    # 校验令牌最大有效期
    duration = exp - iat

    if not 0 < duration <= MAX_TTL:

        raise jwt.InvalidTokenError(
            "服务JWT有效期不合法"
        )

    # 返回经过验证的JWT数据
    return payload


# ==========================================
# 3. 执行跨语言实验
# ==========================================

def main():

    print("Java → Python RS256 JWT 认证实验")

    # 从控制台输入JWT，不在终端回显
    token = getpass(
        "请输入Java签发的JWT："
    ).strip()

    try:

        payload = verify_java_token(token)

        print("\nJWT验证成功")

        print("=" * 40)

        print("签发方：", payload["iss"])

        print("接收方：", payload["aud"])

        print("用户ID：", payload["sub"])

        print("令牌类型：", payload["token_type"])

        print("签发时间：", payload["iat"])

        print("过期时间：", payload["exp"])

        print("令牌ID：", payload["jti"])

        print(
            "有效期：",
            payload["exp"] - payload["iat"],
            "秒",
        )

        print("=" * 40)

        assert payload["sub"] == "10086"

        print("Java → Python 认证实验通过")

    except jwt.ExpiredSignatureError:

        print("JWT已经过期，请重新签发")

    except jwt.InvalidSignatureError:

        print("JWT签名验证失败")

    except jwt.InvalidAudienceError:

        print("JWT接收方不合法")

    except jwt.InvalidIssuerError:

        print("JWT签发方不合法")

    except jwt.InvalidTokenError as exc:

        print(
            "JWT验证失败：",
            type(exc).__name__,
        )


if __name__ == "__main__":

    main()
