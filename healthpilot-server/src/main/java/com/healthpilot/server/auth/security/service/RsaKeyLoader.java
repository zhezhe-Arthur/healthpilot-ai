
package com.healthpilot.server.auth.security.service;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.GeneralSecurityException;
import java.security.KeyFactory;
import java.security.interfaces.RSAPrivateKey;
import java.security.spec.PKCS8EncodedKeySpec;
import java.util.Base64;

/**
 * RSA 密钥加载工具。
 */
public final class RsaKeyLoader {

    private RsaKeyLoader() {
    }

    /**
     * 加载 PKCS#8 格式的 RSA 私钥。
     */
    public static RSAPrivateKey loadPrivateKey(
            Path path
    ) throws IOException, GeneralSecurityException {

        // 1. 读取 PEM 文件
        String pem = Files.readString(path);

        // 2. 删除 PEM 头尾和空白字符
        String content = pem
                .replace("-----BEGIN PRIVATE KEY-----", "")
                .replace("-----END PRIVATE KEY-----", "")
                .replaceAll("\\s+", "");

        // 3. Base64 解码
        byte[] keyBytes = Base64.getDecoder()
                .decode(content);

        // 4. 构造 PKCS#8 密钥描述
        PKCS8EncodedKeySpec keySpec =
                new PKCS8EncodedKeySpec(keyBytes);

        // 5. 恢复 RSA 私钥对象
        KeyFactory factory =
                KeyFactory.getInstance("RSA");

        RSAPrivateKey privateKey =
                (RSAPrivateKey) factory.generatePrivate(keySpec);

        // 6. 校验密钥长度
        if (privateKey.getModulus().bitLength() < 2048) {

            throw new IllegalArgumentException(
                    "RSA私钥长度不能低于2048位"
            );
        }

        return privateKey;
    }
}
