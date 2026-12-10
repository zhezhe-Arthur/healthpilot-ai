
from pathlib import Path

from cryptography.hazmat.primitives import (
    serialization,
)

from cryptography.hazmat.primitives.asymmetric import (
    rsa,
)


def main():
    # 1. 创建密钥保存目录
    # 放在 Git 项目目录之外，
    # 避免私钥被意外提交到 GitHub。
    key_dir = Path(
        "D:/AI/healthpilot-secrets"
    )

    key_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    private_path = (
        key_dir / "java-service-private.pem"
    )

    public_path = (
        key_dir / "java-service-public.pem"
    )

    # 防止重复执行时覆盖已有密钥
    if private_path.exists() or public_path.exists():

        raise FileExistsError(
            "RSA 密钥已经存在，禁止直接覆盖"
        )

    # 2. 生成 RSA 私钥
    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )

    # 3. 根据私钥生成公钥
    public_key = private_key.public_key()

    # 4. 序列化私钥
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,

        # Java 可以通过 PKCS8EncodedKeySpec 读取
        format=serialization.PrivateFormat.PKCS8,

        # 本地开发阶段不额外加密私钥文件
        encryption_algorithm=(
            serialization.NoEncryption()
        ),
    )

    # 5. 序列化公钥
    public_pem = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,

        # Java 和 Python 通用公钥格式
        format=(
            serialization.PublicFormat
            .SubjectPublicKeyInfo
        ),
    )

    # 6. 保存密钥文件
    with private_path.open("xb") as file:
        file.write(private_pem)

    with public_path.open("xb") as file:
        file.write(public_pem)

    # 仅打印文件位置，不打印密钥内容
    print("RSA 密钥生成成功")

    print("私钥位置：", private_path)

    print("公钥位置：", public_path)


if __name__ == "__main__":

    main()
