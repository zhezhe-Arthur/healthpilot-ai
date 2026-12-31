package com.healthpilot.server.scheduling.client;

import com.healthpilot.server.auth.security.service.ServiceJwtIssuer;
import com.healthpilot.server.location.dto.InternalUserLocationResponse;
import com.healthpilot.server.scheduling.dto.ReminderEnvironmentResponse;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

import java.util.Objects;
import java.util.Set;

@Component
public class ReminderEnvironmentClient {

    private static final Logger log =
            LoggerFactory.getLogger(
                    ReminderEnvironmentClient.class
            );

    private static final Set<String> VALID_STATUS =
            Set.of(
                    "COMPLETE",
                    "PARTIAL",
                    "UNAVAILABLE"
            );

    private final RestClient restClient;

    private final ServiceJwtIssuer serviceJwtIssuer;

    public ReminderEnvironmentClient(
            @Qualifier("reminderEnvironmentRestClient")
            RestClient restClient,

            ServiceJwtIssuer serviceJwtIssuer
    ) {

        this.restClient = restClient;
        this.serviceJwtIssuer = serviceJwtIssuer;
    }


    public ReminderEnvironmentResponse collect(
            Long userId,

            InternalUserLocationResponse.Location location
    ) {

        if (location == null) {

            return null;
        }

        try {

            // 每次查询独立签发服务凭证
            String token =
                    serviceJwtIssuer
                            .issueForScheduledEnvironment(
                                    userId
                            );

            ReminderEnvironmentResponse response =
                    restClient.post()

                            .uri(
                                    "/internal/api/v1/environment/reminder"
                            )

                            .contentType(
                                    MediaType.APPLICATION_JSON
                            )

                            .accept(
                                    MediaType.APPLICATION_JSON
                            )

                            .headers(headers ->
                                    headers.setBearerAuth(
                                            token
                                    )
                            )

                            .body(location)

                            .retrieve()

                            .body(
                                    ReminderEnvironmentResponse.class
                            );

            // 校验返回数据
            if (!isValid(response, location)) {

                log.warn(
                        "后台环境查询响应无效"
                );

                return null;
            }

            return response;

        } catch (RestClientException exception) {

            // 环境查询失败不阻断普通提醒
            log.warn(
                    "后台环境查询失败：{}",
                    exception.getClass()
                            .getSimpleName()
            );

            return null;
        }
    }


    private boolean isValid(
            ReminderEnvironmentResponse response,

            InternalUserLocationResponse.Location location
    ) {

        if (response == null

                || response.status() == null

                || !VALID_STATUS.contains(
                response.status()
        )

                || !Objects.equals(
                location.regionKey(),
                response.region_key()
        )) {

            return false;
        }

        if (!isFinite(response.temperature_c())
                || !isFinite(response.humidity_percent())
                || !isFinite(response.aqi())) {

            return false;
        }

        if (response.humidity_percent() != null
                && (
                response.humidity_percent() < 0
                        || response.humidity_percent() > 100
        )) {

            return false;
        }

        if (response.aqi() != null
                && (
                response.aqi() < 0
                        || response.aqi_standard() == null
                        || response.aqi_standard().isBlank()
        )) {

            return false;
        }

        if (response.daylight_minutes() != null
                && (response.daylight_minutes() < 0 || response.daylight_minutes() > 1440)) {
            return false;
        }
        if ((response.weather_condition() != null && (response.weather_condition().isBlank()
                || response.weather_condition().codePointCount(0, response.weather_condition().length()) > 40))
                || (response.aqi_standard() != null && response.aqi_standard().length() > 64)
                || (response.aqi() == null && response.aqi_standard() != null)) {
            return false;
        }
        boolean weather = response.weather_condition() != null || response.temperature_c() != null
                || response.humidity_percent() != null;
        int available = (weather ? 1 : 0) + (response.aqi() != null ? 1 : 0)
                + (response.daylight_minutes() != null ? 1 : 0) + (response.alert_present() != null ? 1 : 0);
        return switch (response.status()) {
            case "COMPLETE" -> available == 4;
            case "PARTIAL" -> available > 0 && available < 4;
            default -> available == 0;
        };
    }


    private boolean isFinite(Double value) {

        return value == null
                || Double.isFinite(value);
    }
}
