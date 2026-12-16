package com.healthpilot.server.agent;

import com.healthpilot.server.config.AgentClientConfig;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import static org.junit.jupiter.api.Assertions.*;

class AgentTransportConfigTest {
    @ParameterizedTest @ValueSource(strings={"http://example.org", "https://user@example.org",
            "https://example.org/foo", "http://localhost:0", "https://example.org?q=1", "file:///tmp"})
    void invalidAgentOriginRejected(String url) {
        assertThrows(IllegalArgumentException.class, () -> new AgentClientConfig().agentRestClient(url, 1, 1));
    }

    @ParameterizedTest @ValueSource(strings={"https://example.org", "http://localhost:8000", "http://[::1]:8000/"})
    void validOrigins(String url) {
        assertNotNull(new AgentClientConfig().agentRestClient(url, 1, 1));
    }
}
