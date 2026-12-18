package com.healthpilot.server.auth;

import com.healthpilot.server.auth.security.service.*;
import io.jsonwebtoken.*;
import org.junit.jupiter.api.*;
import org.junit.jupiter.api.io.TempDir;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

import java.nio.file.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.time.Instant;
import java.util.*;

import static org.junit.jupiter.api.Assertions.*;

@TestInstance(TestInstance.Lifecycle.PER_CLASS)
class SignedCredentialTest {
    @TempDir static Path dir;
    private KeyPair java, python;
    private ServiceJwtVerifier verifier;
    private DelegationJwtService delegation;
    private static final String SID = "22222222-2222-4222-8222-222222222222";

    static Path pem(Path path, Key key) throws Exception {
        String type = key instanceof PrivateKey ? "PRIVATE KEY" : "PUBLIC KEY";
        return Files.writeString(path, "-----BEGIN " + type + "-----\n"
                + Base64.getEncoder().encodeToString(key.getEncoded())
                + "\n-----END " + type + "-----\n");
    }

    @BeforeAll void init() throws Exception {
        KeyPairGenerator g = KeyPairGenerator.getInstance("RSA");
        g.initialize(2048);
        java = g.generateKeyPair();
        python = g.generateKeyPair();
        pem(dir.resolve("java.pem"), java.getPrivate());
        pem(dir.resolve("java.pub"), java.getPublic());
        pem(dir.resolve("python.pub"), python.getPublic());
        verifier = new ServiceJwtVerifier(dir.resolve("python.pub").toString(),
                "agent", "internal", "agent", 30, 3);
        delegation = delegate("java.pub");
    }

    private DelegationJwtService delegate(String file) {
        return new DelegationJwtService(dir.resolve("java.pem").toString(), dir.resolve(file).toString(),
                "java", "delegation", "agent", 180, 3);
    }

    @Test void rsaAndMismatch() throws Exception {
        assertEquals(java.getPrivate(), RsaKeyLoader.loadPrivateKey(dir.resolve("java.pem")));
        assertEquals(java.getPublic(), RsaKeyLoader.loadPublicKey(dir.resolve("java.pub")));
        assertThrows(IllegalStateException.class, () -> delegate("python.pub"));
        assertThrows(NoSuchFileException.class, () -> RsaKeyLoader.loadPrivateKey(dir.resolve("absent")));
        assertThrows(NoSuchFileException.class, () -> RsaKeyLoader.loadPublicKey(dir.resolve("absent")));
    }

    @ParameterizedTest @ValueSource(strings={"weak", "ec", "raw", "duplicate"})
    void rejectInvalidKeyMaterial(String kind) throws Exception {
        KeyPairGenerator g = KeyPairGenerator.getInstance(kind.equals("ec") ? "EC" : "RSA");
        g.initialize(kind.equals("ec") ? 256 : 1024);
        KeyPair pair = kind.equals("ec") || kind.equals("weak") ? g.generateKeyPair() : java;
        Path priv = pem(dir.resolve("bad.key"), pair.getPrivate());
        Path pub = pem(dir.resolve("bad.pub"), pair.getPublic());
        if (kind.equals("raw")) {
            Files.writeString(priv, Base64.getEncoder().encodeToString(pair.getPrivate().getEncoded()));
            Files.writeString(pub, Base64.getEncoder().encodeToString(pair.getPublic().getEncoded()));
        }
        if (kind.equals("duplicate")) {
            Files.writeString(priv, "-----BEGIN PRIVATE KEY-----\n" + Files.readString(priv));
            Files.writeString(pub, "-----BEGIN PUBLIC KEY-----\n" + Files.readString(pub));
        }
        Class<? extends Exception> error = kind.equals("ec")
                ? GeneralSecurityException.class : IllegalArgumentException.class;
        assertThrows(error, () -> RsaKeyLoader.loadPrivateKey(priv));
        assertThrows(error, () -> RsaKeyLoader.loadPublicKey(pub));
    }

    private Map<String, Object> claims(boolean service) {
        long now = Instant.now().getEpochSecond();
        Map<String,Object> map = new HashMap<>();
        map.put("iss", service ? "agent" : "java");
        map.put("sub", service ? "agent" : "42");
        map.put("aud", service ? "internal" : "delegation");
        map.put("token_type", service ? "service" : "delegation");
        map.put("iat", now);
        map.put("exp", now + 30);
        map.put("jti", UUID.randomUUID().toString());
        if (service) {
            map.put("delegation_sha256", "a".repeat(64));
        } else {
            map.put("delegate", "agent");
            map.put("scope", "health-profile:read");
            map.put("sid", SID);
        }
        return map;
    }

    private String sign(Map<String,Object> payload, KeyPair key) {
        return Jwts.builder().claims(payload).signWith(key.getPrivate(), Jwts.SIG.RS256).compact();
    }

    private void verifyDelegation(String token) throws Exception {
        String hash = HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
                .digest(token.getBytes(StandardCharsets.US_ASCII)));
        delegation.verify(token, hash);
    }

    @Test void serviceSignatureAlgorithmAndTime() {
        Map<String,Object> payload = claims(true);
        String token = sign(payload, python);
        assertEquals("agent", verifier.verify(token).getSubject());
        int at = token.lastIndexOf('.') + 1;
        String changed = token.substring(0, at) + (token.charAt(at) == 'A' ? 'B' : 'A') + token.substring(at+1);
        assertThrows(JwtException.class, () -> verifier.verify(changed));
        assertThrows(JwtException.class, () -> verifier.verify(sign(payload, java)));
        String wrongAlg = Jwts.builder().claims(payload).signWith(python.getPrivate(), Jwts.SIG.RS512).compact();
        assertThrows(JwtException.class, () -> verifier.verify(wrongAlg));
        long now = Instant.now().getEpochSecond();
        payload.put("iat", now + 20);
        payload.put("exp", now + 40);
        assertThrows(JwtException.class, () -> verifier.verify(sign(payload, python)));
    }

    @ParameterizedTest @ValueSource(strings={"iss","aud","sub","iat","exp","jti","token_type","delegation_sha256"})
    void requiredServiceClaims(String name) {
        var payload = claims(true);
        payload.remove(name);
        String token = sign(payload, python);
        assertThrows(JwtException.class, () -> verifier.verify(token));
        if (!Set.of("exp","iat").contains(name)) {
            payload.put(name, name.equals("aud") ? List.of("internal", "other") : "other");
            String altered = sign(payload, python);
            assertThrows(JwtException.class, () -> verifier.verify(altered));
        }
    }

    @ParameterizedTest @ValueSource(strings={"sub","sid","scope","delegate","aud","jti","token_type"})
    void requiredDelegationClaims(String name) {
        var payload = claims(false);
        payload.remove(name);
        String missing = sign(payload, java);
        assertThrows(JwtException.class, () -> verifyDelegation(missing));
        payload.put(name, name.equals("aud") ? List.of("delegation", "other") : "other");
        String wrong = sign(payload, java);
        assertThrows(JwtException.class, () -> verifyDelegation(wrong));
    }

    @ParameterizedTest @ValueSource(strings={"health-goals:write", "health-profile:read health-goals:write",
            "health-goals:read health-goals:read", "health-goals:read ", "health-profile:read  health-goals:read"})
    void unexpectedOrDuplicateScope(String scope) {
        var payload = claims(false);
        payload.put("scope", scope);
        assertThrows(JwtException.class, () -> verifyDelegation(sign(payload, java)));
    }

    @ParameterizedTest @ValueSource(strings={"0","-1","01","9223372036854775808"})
    void invalidUser(String subject) {
        var payload = claims(false);
        payload.put("sub", subject);
        String token = sign(payload, java);
        assertThrows(JwtException.class, () -> verifyDelegation(token));
    }

    @ParameterizedTest @ValueSource(strings={"", "invalid", "AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA",
            "22222222-2222-1222-8222-222222222222", "22222222-2222-4222-7222-222222222222"})
    void invalidSidOnBothBoundaries(String sid) {
        assertThrows(JwtException.class, () -> delegation.issue(42L, sid));
        var payload = claims(false);
        payload.put("sid", sid);
        String token = sign(payload, java);
        assertThrows(JwtException.class, () -> verifyDelegation(token));
    }

    @Test void cannotSubstituteServiceOrAccess() {
        var payload = claims(false);
        for (String type : List.of("service", "access")) {
            payload.put("token_type", type);
            String token = sign(payload, java);
            assertThrows(JwtException.class, () -> verifyDelegation(token));
        }
        var issuer = new ServiceJwtIssuer(dir.resolve("java.pem").toString(), "java", "agent", 30);
        assertThrows(JwtException.class, () -> verifyDelegation(issuer.issue(42L)));
    }
}
