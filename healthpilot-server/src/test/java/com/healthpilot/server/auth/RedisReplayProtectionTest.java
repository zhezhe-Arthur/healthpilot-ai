package com.healthpilot.server.auth;

import com.healthpilot.server.auth.security.service.RedisReplayProtection;
import com.healthpilot.server.auth.security.service.RedisReplayProtection.*;
import io.jsonwebtoken.JwtException;
import org.junit.jupiter.api.*;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.mockito.ArgumentCaptor;
import org.springframework.data.redis.RedisConnectionFailureException;
import org.springframework.data.redis.connection.lettuce.LettuceConnectionFactory;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.ValueOperations;

import java.net.URI;
import java.time.*;
import java.util.*;
import java.util.concurrent.*;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

class RedisReplayProtectionTest {
    private final String prefix = "healthpilot:test:" + UUID.randomUUID();
    private final String jti = UUID.randomUUID().toString();
    private final StringRedisTemplate redis = mock(StringRedisTemplate.class);
    @SuppressWarnings("unchecked")
    private final ValueOperations<String,String> ops = mock(ValueOperations.class);
    private final RedisReplayProtection replay = new RedisReplayProtection(redis, prefix, 3);

    @BeforeEach void setup() {
        when(redis.opsForValue()).thenReturn(ops);
    }

    @Test void atomicSetIncludesSkewAndFraction() {
        var ttl = ArgumentCaptor.forClass(Duration.class);
        when(ops.setIfAbsent(anyString(), eq("1"), any(Duration.class))).thenReturn(true, false, null);
        Instant exp = Instant.now().plusMillis(10750);
        replay.consume("agent", jti, exp);
        verify(ops).setIfAbsent(eq(prefix + ":agent:" + jti), eq("1"), ttl.capture());
        assertEquals(Duration.ofSeconds(14), ttl.getValue());
        assertThrows(ReplayAttackException.class, () -> replay.consume("agent", jti, exp));
        assertThrows(ReplayProtectionUnavailableException.class, () -> replay.consume("agent", jti, exp));
    }

    @Test void unavailableStopsWithoutRetry() {
        when(ops.setIfAbsent(anyString(), anyString(), any(Duration.class)))
                .thenThrow(new RedisConnectionFailureException("test"));
        assertThrows(ReplayProtectionUnavailableException.class,
                () -> replay.consume("agent", jti, Instant.now().plusSeconds(30)));
        verify(ops).setIfAbsent(anyString(), anyString(), any(Duration.class));
    }

    @Test void alreadyExpiredDoesNotWriteEvenWithinLeeway() {
        assertThrows(JwtException.class, () -> replay.consume("agent", jti, Instant.now().minusMillis(1)));
        verifyNoInteractions(ops);
    }

    @Test
    @EnabledIfEnvironmentVariable(named="TEST_REDIS_URL", matches=".+")
    void realRedisOnlyOneWinner() throws Exception {
        URI uri = URI.create(System.getenv("TEST_REDIS_URL"));
        assertEquals("redis", uri.getScheme());
        assertTrue(Set.of("localhost","127.0.0.1").contains(uri.getHost()));
        assertTrue(Set.of("", "/", "/0").contains(uri.getPath()));
        var factory = new LettuceConnectionFactory(uri.getHost(), uri.getPort() < 0 ? 6379 : uri.getPort());
        factory.afterPropertiesSet();
        var template = new StringRedisTemplate(factory);
        var protection = new RedisReplayProtection(template, prefix, 3);
        var pool = Executors.newFixedThreadPool(40);
        var gate = new CyclicBarrier(40);
        String other = UUID.randomUUID().toString();
        try {
            Instant exp = Instant.now().plusSeconds(30);
            var results = new ArrayList<Future<Boolean>>();
            for (int n=0; n<40; n++) {
                results.add(pool.submit(() -> {
                    gate.await(10, TimeUnit.SECONDS);
                    try {
                        protection.consume("agent", jti, exp);
                        return true;
                    } catch (ReplayAttackException expected) {
                        return false;
                    }
                }));
            }
            int winners = 0;
            for (var r : results) if (r.get(15, TimeUnit.SECONDS)) winners++;
            assertEquals(1, winners);
            long ttl = template.getExpire(prefix + ":agent:" + jti, TimeUnit.MILLISECONDS);
            assertTrue(ttl > 0 && ttl <= 33000);
            protection.consume("agent", other, exp);
            assertThrows(ReplayAttackException.class, () -> protection.consume("agent", other, exp));
        } finally {
            pool.shutdownNow();
            try {
                template.delete(List.of(prefix + ":agent:" + jti, prefix + ":agent:" + other));
            } finally {
                factory.destroy();
            }
        }
    }
}
