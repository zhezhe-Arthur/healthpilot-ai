package com.healthpilot.server.scheduling.dto;

import java.util.List;

public record HealthNotificationPageResponse(

        List<HealthNotificationResponse> notifications,

        boolean hasNext,

        String nextBeforeId,

        long unreadCount

) {

    public HealthNotificationPageResponse {

        notifications = List.copyOf(notifications);
    }
}