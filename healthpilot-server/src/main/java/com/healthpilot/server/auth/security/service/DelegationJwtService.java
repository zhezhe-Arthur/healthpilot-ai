package com.healthpilot.server.auth.security.service;

import io.jsonwebtoken.Claims;
import io.jsonwebtoken.JwtException;
import io.jsonwebtoken.JwtParser;
import io.jsonwebtoken.Jwts;

import java.nio.file.Path;
import java.nio.charset.StandardCharsets;

import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.interfaces.RSAPrivateKey;
import java.security.interfaces.RSAPublicKey;

import java.time.Instant;

import java.util.Date;
import java.util.HexFormat;
import java.util.Set;
import java.util.UUID;

/**
 * 用户委托授权 JWT 服务。
 */
public class DelegationJwtService {

    // 健康画像只读权限
    public static final String HEALTH_PROFILE_READ =
            "health-profile:read";

    // 健康目标只读权限
    public static final String HEALTH_GOALS_READ =
            "health-goals:read";

    // 用户所在地只读权限
    public static final String USER_LOCATION_READ =
            "user-location:read";

    // 用户长期记忆只读权限
    public static final String USER_MEMORIES_READ =
            "user-memories:read";


    // 旧版聊天权限：画像和目标
    private static final String LEGACY_CHAT_READ =

            HEALTH_PROFILE_READ + " "
                    + HEALTH_GOALS_READ;


    // 上一版聊天权限：画像、目标和所在地
    private static final String LOCATION_CHAT_READ =

            LEGACY_CHAT_READ + " "
                    + USER_LOCATION_READ;


    // 最新聊天权限：画像、目标、所在地和长期记忆
    private static final String CHAT_READ =

            LOCATION_CHAT_READ + " "
                    + USER_MEMORIES_READ;


    // 允许的委托权限白名单
    private static final Set<String> READ_GRANTS = Set.of(

            HEALTH_PROFILE_READ,

            HEALTH_GOALS_READ,

            USER_LOCATION_READ,

            USER_MEMORIES_READ,

            LEGACY_CHAT_READ,

            HEALTH_GOALS_READ + " " + HEALTH_PROFILE_READ,

            LOCATION_CHAT_READ,

            CHAT_READ
    );

    private final RSAPrivateKey privateKey;

    private final JwtParser parser;

    private final String issuer;

    private final String audience;

    private final String delegate;

    private final long expirationSeconds;

    private final long leewaySeconds;

    /**
     * 已验证的用户委托上下文。
     */
    public record DelegatedUserContext(
            Long userId,
            String sessionId,
            String delegate,
            String scope,
            String jti,
            Instant expiresAt
    ) {
    }

    /**
     * 初始化委托授权服务。
     */
    public DelegationJwtService(
            String privateKeyPath,
            String publicKeyPath,
            String issuer,
            String audience,
            String delegate,
            long expirationSeconds,
            long leewaySeconds
    ) {

        // 1. 校验配置
        if (expirationSeconds <= 0
                || expirationSeconds > 300) {

            throw new IllegalArgumentException(
                    "委托JWT有效期必须在1到300秒之间"
            );
        }

        if (leewaySeconds < 0
                || leewaySeconds > 10) {

            throw new IllegalArgumentException(
                    "委托JWT时间容差不合法"
            );
        }

        if (issuer == null || issuer.isBlank()
                || audience == null || audience.isBlank()
                || delegate == null || delegate.isBlank()) {

            throw new IllegalArgumentException(
                    "委托JWT身份配置不能为空"
            );
        }

        // 2. 加载 RSA 密钥
        RSAPublicKey publicKey;

        try {

            this.privateKey = RsaKeyLoader.loadPrivateKey(
                    Path.of(privateKeyPath)
            );

            publicKey = RsaKeyLoader.loadPublicKey(
                    Path.of(publicKeyPath)
            );

            // 确保公钥和私钥属于同一密钥对
            if (!privateKey.getModulus().equals(
                    publicKey.getModulus()
            )) {

                throw new IllegalArgumentException(
                        "委托JWT公钥与私钥不匹配"
                );
            }

        } catch (Exception ex) {

            throw new IllegalStateException(
                    "委托JWT密钥加载失败",
                    ex
            );
        }

        // 3. 初始化 JWT 验证器
        this.parser = Jwts.parser()

                .verifyWith(publicKey)

                .sig()
                .clear()
                .add(Jwts.SIG.RS256)
                .and()

                .requireIssuer(issuer)

                .requireAudience(audience)

                .require("token_type", "delegation")

                .require("delegate", delegate)

                .clockSkewSeconds(leewaySeconds)

                .build();

        this.issuer = issuer;

        this.audience = audience;

        this.delegate = delegate;

        this.expirationSeconds = expirationSeconds;

        this.leewaySeconds = leewaySeconds;
    }

    /**
     * 为已经认证的用户签发委托凭证。
     */
    public String issue(Long userId, String sessionId) {
        return issue(userId, sessionId, HEALTH_PROFILE_READ);
    }

    // 聊天请求委托画像、目标和所在地三项只读权限。
    public String issueForChat(Long userId, String sessionId) {
        return issue(userId, sessionId, CHAT_READ);
    }

    private String issue(Long userId, String sessionId, String scope) {

        // 1. 校验可信用户ID
        if (userId == null || userId <= 0) {

            throw new IllegalArgumentException(
                    "用户ID不合法"
            );
        }

        validateSessionId(sessionId);

        Instant now = Instant.now();

        // 2. 构造并签发委托JWT
        return Jwts.builder()

                .issuer(issuer)

                .audience()
                .add(audience)
                .and()

                .subject(userId.toString())

                .claim("sid", sessionId)

                .claim("token_type", "delegation")

                .claim("delegate", delegate)

                .claim("scope", scope)

                .issuedAt(Date.from(now))

                .expiration(
                        Date.from(
                                now.plusSeconds(expirationSeconds)
                        )
                )

                .id(UUID.randomUUID().toString())

                .signWith(
                        privateKey,
                        Jwts.SIG.RS256
                )

                .compact();
    }

    /**
     * 验证委托JWT及其与Service JWT的绑定关系。
     *
     * expectedHash 必须来自已经验签的Service JWT。
     */
    public DelegatedUserContext verify(
            String token,
            String expectedHash
    ) {

        // 1. 校验委托凭证格式
        if (token == null
                || token.isBlank()
                || token.length() > 8192
                || !token.matches(
                "[A-Za-z0-9_-]+\\."
                        + "[A-Za-z0-9_-]+\\."
                        + "[A-Za-z0-9_-]+"
        )) {

            throw new JwtException(
                    "委托JWT格式不合法"
            );
        }

        // 2. 验证凭证绑定关系
        verifyBinding(token, expectedHash);

        // 3. 验证JWT签名及标准声明
        Claims claims = parser

                .parseSignedClaims(token)

                .getPayload();

        // 4. 严格校验接收方
        if (!Set.of(audience).equals(
                claims.getAudience()
        )) {

            throw new JwtException(
                    "委托JWT接收方不合法"
            );
        }

        // 5. 校验时间声明
        validateTime(claims);

        // 6. 解析用户ID
        Long userId = parseUserId(
                claims.getSubject()
        );

        // 7. 登录会话必须来自已验签的委托凭证
        String sessionId = claims.get("sid", String.class);
        validateSessionId(sessionId);

        // 8. 校验委托凭证唯一标识
        validateJti(claims.getId());

        // 9. 仅接受已知只读权限组合，不为旧的单权限凭证提权。
        String scope = claims.get("scope", String.class);
        if (scope == null || !READ_GRANTS.contains(scope)) {
            throw new JwtException("委托权限不合法");
        }
        return new DelegatedUserContext(
                userId,
                sessionId,
                delegate,
                scope,
                claims.getId(),
                claims.getExpiration().toInstant()
        );
    }

    /**
     * 校验两个JWT之间的绑定关系。
     */
    private void verifyBinding(
            String token,
            String expectedHash
    ) {

        if (expectedHash == null
                || !expectedHash.matches("[0-9a-f]{64}")) {

            throw new JwtException(
                    "委托凭证摘要格式不合法"
            );
        }

        try {

            MessageDigest digest =
                    MessageDigest.getInstance("SHA-256");

            byte[] actualHash = digest.digest(
                    token.getBytes(StandardCharsets.US_ASCII)
            );

            byte[] expectedHashBytes =
                    HexFormat.of().parseHex(expectedHash);

            if (!MessageDigest.isEqual(
                    actualHash,
                    expectedHashBytes
            )) {

                throw new JwtException(
                        "委托凭证绑定验证失败"
                );
            }

        } catch (NoSuchAlgorithmException ex) {

            throw new IllegalStateException(
                    "SHA-256算法不可用",
                    ex
            );
        }
    }

    /**
     * 校验委托凭证时间声明。
     */
    private void validateTime(Claims claims) {

        Date issuedAt = claims.getIssuedAt();

        Date expiration = claims.getExpiration();

        if (issuedAt == null || expiration == null) {

            throw new JwtException(
                    "委托JWT缺少时间声明"
            );
        }

        long iat =
                issuedAt.toInstant().getEpochSecond();

        long exp =
                expiration.toInstant().getEpochSecond();

        long now =
                Instant.now().getEpochSecond();

        if (iat > now + leewaySeconds) {

            throw new JwtException(
                    "委托JWT签发时间不合法"
            );
        }

        long duration = exp - iat;

        if (duration <= 0
                || duration > expirationSeconds) {

            throw new JwtException(
                    "委托JWT有效期不合法"
            );
        }
    }

    /**
     * 解析并校验用户ID。
     */
    private Long parseUserId(String subject) {

        if (subject == null
                || !subject.matches("[1-9][0-9]{0,18}")) {

            throw new JwtException(
                    "委托用户ID不合法"
            );
        }

        try {

            return Long.parseLong(subject);

        } catch (NumberFormatException ex) {

            throw new JwtException(
                    "委托用户ID超出允许范围",
                    ex
            );
        }
    }

    /**
     * 登录会话只接受标准小写 UUID4，签发与验签采用同一规则。
     */
    private void validateSessionId(String sessionId) {

        if (sessionId == null || sessionId.length() != 36) {
            throw new JwtException("用户登录会话ID不合法");
        }

        try {
            UUID uuid = UUID.fromString(sessionId);

            if (!uuid.toString().equals(sessionId)
                    || uuid.version() != 4
                    || uuid.variant() != 2) {
                throw new JwtException("用户登录会话ID格式不合法");
            }
        } catch (IllegalArgumentException ex) {
            throw new JwtException("用户登录会话ID不合法", ex);
        }
    }

    /**
     * 校验UUID4唯一标识。
     */
    private void validateJti(String jti) {

        if (jti == null || jti.length() != 36) {

            throw new JwtException(
                    "委托JWT唯一标识不合法"
            );
        }

        try {

            UUID uuid = UUID.fromString(jti);

            if (!uuid.toString().equals(jti)
                    || uuid.version() != 4
                    || uuid.variant() != 2) {

                throw new JwtException(
                        "委托JWT唯一标识格式不合法"
                );
            }

        } catch (IllegalArgumentException ex) {

            throw new JwtException(
                    "委托JWT唯一标识不合法",
                    ex
            );
        }
    }
}
