import argparse

from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

def main():

    # 1. 解析命令行参数
    parser = argparse.ArgumentParser(
        description="生成服务 RSA 密钥"
    )

    parser.add_argument(
        "--service",
        choices=["java", "python"],
        default="java",
        help="需要生成密钥的服务名称",
    )

    args = parser.parse_args()

    service = args.service

    # 2. 初始化密钥存储目录
    key_dir = Path("D:/AI/healthpilot-secrets")

    key_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    private_path = (
        key_dir / f"{service}-service-private.pem"
    )

    public_path = (
        key_dir / f"{service}-service-public.pem"
    )

    # 3. 禁止覆盖已有密钥
    if private_path.exists() or public_path.exists():
        raise FileExistsError(
            f"{service} 服务 RSA 密钥已经存在，禁止覆盖"
        )

    # 4. 生成 RSA 密钥对
    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )

    public_key = private_key.public_key()

    # 5. 序列化私钥
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )

    # 6. 序列化公钥
    public_pem = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )

    # 7. 保存密钥文件
    with private_path.open("xb") as file:
        file.write(private_pem)

    with public_path.open("xb") as file:
        file.write(public_pem)

    # 8. 输出生成结果
    print(f"{service} 服务 RSA 密钥生成成功")
    print("私钥位置：", private_path)
    print("公钥位置：", public_path)


if __name__ == "__main__":
    main()