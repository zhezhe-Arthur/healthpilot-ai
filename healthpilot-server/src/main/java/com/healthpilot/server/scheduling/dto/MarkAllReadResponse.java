package com.healthpilot.server.scheduling.dto;

public record MarkAllReadResponse(

        int updatedCount,

        long unreadCount

) {
}