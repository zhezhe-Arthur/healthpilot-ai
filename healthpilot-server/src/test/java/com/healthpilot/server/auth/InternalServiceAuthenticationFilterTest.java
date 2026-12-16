package com.healthpilot.server.auth;

import com.healthpilot.server.auth.security.InternalServiceAuthenticationFilter;
import com.healthpilot.server.auth.security.service.InternalServiceAuthenticator;
import jakarta.servlet.FilterChain;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.mock.web.*;
import org.springframework.security.core.context.SecurityContextHolder;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class InternalServiceAuthenticationFilterTest {
    @ParameterizedTest @ValueSource(strings={"no-auth","no-grant","scheme","malformed","long","auth-twice","grant-twice"})
    void malformedHeadersNeverReachBusiness(String kind) throws Exception {
        var auth = mock(InternalServiceAuthenticator.class);
        var filter = new InternalServiceAuthenticationFilter(auth);
        var req = new MockHttpServletRequest();
        var res = new MockHttpServletResponse();
        var chain = mock(FilterChain.class);
        if (!kind.equals("no-auth")) req.addHeader("Authorization", switch(kind) {
            case "scheme" -> "Basic a.b.c";
            case "malformed" -> "Bearer a.b";
            case "long" -> "Bearer " + "a".repeat(8200) + ".b.c";
            default -> "Bearer a.b.c";
        });
        if (!kind.equals("no-grant")) req.addHeader("X-User-Delegation", "x.y.z");
        if (kind.equals("auth-twice")) req.addHeader("Authorization", "Bearer a.b.c");
        if (kind.equals("grant-twice")) req.addHeader("X-User-Delegation", "x.y.z");
        filter.doFilter(req, res, chain);
        assertEquals(401, res.getStatus());
        assertNull(SecurityContextHolder.getContext().getAuthentication());
        assertFalse(res.getContentAsString().contains("x.y.z"));
        verifyNoInteractions(auth, chain);
    }
}
