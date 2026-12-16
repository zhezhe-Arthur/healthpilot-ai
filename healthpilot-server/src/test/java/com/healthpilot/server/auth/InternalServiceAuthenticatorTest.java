package com.healthpilot.server.auth;

import com.healthpilot.server.auth.security.SessionService;
import com.healthpilot.server.auth.security.service.*;
import com.healthpilot.server.auth.security.service.DelegationJwtService.DelegatedUserContext;
import io.jsonwebtoken.*;
import org.junit.jupiter.api.*;
import org.springframework.dao.DataAccessResourceFailureException;
import java.time.Instant;
import java.util.*;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class InternalServiceAuthenticatorTest {
    private final ServiceJwtVerifier verifier = mock(ServiceJwtVerifier.class);
    private final DelegationJwtService delegation = mock(DelegationJwtService.class);
    private final RedisReplayProtection replay = mock(RedisReplayProtection.class);
    private final SessionService sessions = mock(SessionService.class);
    private final InternalServiceAuthenticator auth =
            new InternalServiceAuthenticator(verifier, delegation, replay, sessions);
    private final String sid = UUID.randomUUID().toString();
    private final String jti = UUID.randomUUID().toString();
    private final String hash = "b".repeat(64);
    private final Instant end = Instant.now().plusSeconds(30);
    private final Claims claims = mock(Claims.class);

    @BeforeEach void prepare() {
        when(verifier.verify("service.raw.test")).thenReturn(claims);
        when(claims.get("delegation_sha256", String.class)).thenReturn(hash);
        when(claims.getSubject()).thenReturn("agent");
        when(claims.getId()).thenReturn(jti);
        when(claims.getExpiration()).thenReturn(Date.from(end));
        when(sessions.isSessionActive(sid, 42L)).thenReturn(true);
        grant(end);
    }

    void grant(Instant expiry) {
        when(delegation.verify("grant.raw.test", hash)).thenReturn(
                new DelegatedUserContext(42L, sid, "agent", "health-profile:read", "grant-id", expiry));
    }

    private InternalServiceAuthenticator.InternalAuthenticationContext run() {
        return auth.authenticate("service.raw.test", "grant.raw.test");
    }

    @Test void trustedContextAndOrder() {
        var ctx = run();
        assertEquals(42L, ctx.userId());
        assertEquals(sid, ctx.sessionId());
        assertEquals("agent", ctx.serviceName());
        assertEquals("health-profile:read", ctx.scope());
        assertEquals(jti, ctx.serviceJti());
        assertEquals("grant-id", ctx.delegationJti());
        assertFalse(ctx.toString().contains(".raw.test"));
        var order = inOrder(verifier, delegation, sessions, replay);
        order.verify(verifier).verify("service.raw.test");
        order.verify(delegation).verify("grant.raw.test", hash);
        order.verify(sessions).isSessionActive(sid, 42L);
        order.verify(replay).consume("agent", jti, Date.from(end).toInstant());
    }

    @Test void invalidSignatureDoesNotConsume() {
        when(verifier.verify("service.raw.test")).thenThrow(new JwtException("bad"));
        assertThrows(JwtException.class, this::run);
        verifyNoInteractions(sessions, replay, delegation);
    }

    @Test void rejectServiceMismatchBeforeSession() {
        when(claims.getSubject()).thenReturn("different");
        assertThrows(JwtException.class, this::run);
        verifyNoInteractions(sessions, replay);
    }

    @Test void rejectInactiveAndUnavailableWithoutConsumption() {
        when(sessions.isSessionActive(sid, 42L)).thenReturn(false)
                .thenThrow(new DataAccessResourceFailureException("test"));
        assertThrows(JwtException.class, this::run);
        assertThrows(DataAccessResourceFailureException.class, this::run);
        verifyNoInteractions(replay);
    }

    @Test void strictFinalExpirationEvenWithinVerifierTolerance() {
        Instant expired = Instant.now().minusSeconds(1);
        grant(expired);
        assertThrows(JwtException.class, this::run);
        grant(end);
        when(claims.getExpiration()).thenReturn(Date.from(expired));
        assertThrows(JwtException.class, this::run);
        verify(replay, times(2)).consume(eq("agent"), eq(jti), any());
    }
}
