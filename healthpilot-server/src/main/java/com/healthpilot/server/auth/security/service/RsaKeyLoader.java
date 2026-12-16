
package com.healthpilot.server.auth.security.service;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.GeneralSecurityException;
import java.security.KeyFactory;
import java.security.interfaces.RSAPrivateKey;
import java.security.spec.PKCS8EncodedKeySpec;
import java.util.Base64;

import java.security.interfaces.RSAPublicKey;
import java.security.spec.X509EncodedKeySpec;

/**
 * RSA 密钥加载工具。
 */
public final class RsaKeyLoader {

    private RsaKeyLoader() {
    }

    private static byte[] readPem(Path path, String type) throws IOException {
        String pem = Files.readString(path).strip();
        String begin = "-----BEGIN " + type + "-----";
        String end = "-----END " + type + "-----";
        if (!pem.startsWith(begin) || !pem.endsWith(end)) {
            throw new IllegalArgumentException("RSA密钥PEM格式不合法");
        }
        // 仅移除最外层标记，重复标记或拼接的其他凭证必须拒绝。
        String body = pem.substring(begin.length(), pem.length() - end.length());
        return Base64.getDecoder().decode(body.replaceAll("\\s+", ""));
    }

    /**
     * 加载 PKCS#8 格式的 RSA 私钥。
     */
    public static RSAPrivateKey loadPrivateKey(
            Path path
    ) throws IOException, GeneralSecurityException {

        byte[] keyBytes = readPem(path, "PRIVATE KEY");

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

    /**
     * 加载 SubjectPublicKeyInfo 格式的 RSA 公钥。
     */
    public static RSAPublicKey loadPublicKey(
            Path path
    ) throws IOException, GeneralSecurityException {

        byte[] keyBytes = readPem(path, "PUBLIC KEY");

        X509EncodedKeySpec keySpec =
                new X509EncodedKeySpec(keyBytes);

        // 6. 恢复 RSA 公钥对象
        KeyFactory factory =
                KeyFactory.getInstance("RSA");

        RSAPublicKey publicKey =
                (RSAPublicKey) factory.generatePublic(keySpec);

        // 7. 校验 RSA 密钥长度
        if (publicKey.getModulus().bitLength() < 2048) {

            throw new IllegalArgumentException(
                    "RSA公钥长度不能低于2048位"
            );
        }

        return publicKey;
    }
}
