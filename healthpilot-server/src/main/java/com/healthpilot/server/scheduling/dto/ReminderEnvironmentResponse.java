package com.healthpilot.server.scheduling.dto;

/**
 * 后台健康任务环境查询结果。
 */
public record ReminderEnvironmentResponse(

        String region_key,

        String status,

        String weather_condition,

        Double temperature_c,

        Double humidity_percent,

        Double aqi,

        String aqi_standard,

        Integer daylight_minutes,

        Boolean alert_present

) {
}