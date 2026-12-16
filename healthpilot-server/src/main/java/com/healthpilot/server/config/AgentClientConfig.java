
package com.healthpilot.server.config;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.web.client.RestClient;

import java.net.URI;
import java.net.http.HttpClient;
import java.time.Duration;

/**
 * Python Agent HTTP 客户端配置。
 */
@Configuration
public class AgentClientConfig {

    @Bean("agentRestClient")
    public RestClient agentRestClient(

            @Value("${agent.base-url}")
            String baseUrl,

            @Value("${agent.connect-timeout-seconds}")
            long connectTimeoutSeconds,

            @Value("${agent.read-timeout-seconds}")
            long readTimeoutSeconds
    ) {

        URI origin = URI.create(baseUrl);
        String host = origin.getHost();
        boolean loopback = "localhost".equalsIgnoreCase(host)
                || "127.0.0.1".equals(host) || "[::1]".equals(host);
        boolean secure = "https".equalsIgnoreCase(origin.getScheme())
                || (loopback && "http".equalsIgnoreCase(origin.getScheme()));
        if (host == null || !secure || origin.getUserInfo() != null || origin.getQuery() != null
                || origin.getFragment() != null || origin.getPort() == 0 || origin.getPort() > 65535
                || (!origin.getRawPath().isEmpty() && !"/".equals(origin.getRawPath()))) {
            throw new IllegalArgumentException("Agent服务地址不合法，非本机服务必须使用HTTPS");
        }

        // 1. 配置JDK底层HTTP客户端
        HttpClient httpClient = HttpClient
                .newBuilder()
                .proxy(HttpClient.Builder.NO_PROXY)
                // 避免与Uvicorn产生HTTP/2升级兼容问题
                .version(HttpClient.Version.HTTP_1_1)
                // 建立连接的超时时间
                .connectTimeout(
                        Duration.ofSeconds(
                                connectTimeoutSeconds
                        )
                )

                // 禁止自动跟随重定向
                .followRedirects(
                        HttpClient.Redirect.NEVER
                )

                .build();

        // 2. 创建Spring HTTP请求工厂
        JdkClientHttpRequestFactory requestFactory =
                new JdkClientHttpRequestFactory(
                        httpClient
                );

        // 3. 设置读取超时时间
        requestFactory.setReadTimeout(
                Duration.ofSeconds(
                        readTimeoutSeconds
                )
        );

        // 4. 创建RestClient
        return RestClient.builder()

                // Python服务地址
                .baseUrl(baseUrl)

                // 底层HTTP请求实现
                .requestFactory(requestFactory)

                .build();
    }
}
