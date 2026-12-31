package com.healthpilot.server.scheduling.controller;

import com.healthpilot.server.auth.security.AuthenticatedUser;
import com.healthpilot.server.common.ApiResponse;

import com.healthpilot.server.scheduling.dto.HealthReminderSettingsResponse;
import com.healthpilot.server.scheduling.dto.UpdateHealthReminderSettingsRequest;

import com.healthpilot.server.scheduling.service.HealthReminderSettingsService;

import jakarta.validation.Valid;

import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;

import org.springframework.security.core.annotation.AuthenticationPrincipal;

import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/health-reminder-settings")
public class HealthReminderSettingsController {

    private final HealthReminderSettingsService
            settingsService;


    public HealthReminderSettingsController(
            HealthReminderSettingsService settingsService
    ) {

        this.settingsService = settingsService;
    }


    /**
     * 1. 查询当前用户提醒设置。
     */
    @GetMapping
    public ResponseEntity<ApiResponse<HealthReminderSettingsResponse>>
    getMySettings(

            @AuthenticationPrincipal
            AuthenticatedUser currentUser
    ) {

        HealthReminderSettingsResponse response =
                settingsService.getMySettings(
                        currentUser.id()
                );

        return success(response);
    }


    /**
     * 2. 更新用户提醒配置。
     */
    @PutMapping
    public ResponseEntity<ApiResponse<HealthReminderSettingsResponse>>
    updateMySettings(

            @AuthenticationPrincipal
            AuthenticatedUser currentUser,

            @Valid
            @RequestBody
            UpdateHealthReminderSettingsRequest request
    ) {

        HealthReminderSettingsResponse response =
                settingsService.updateMySettings(

                        currentUser.id(),

                        request
                );

        return success(response);
    }


    private <T>
    ResponseEntity<ApiResponse<T>> success(
            T data
    ) {

        return ResponseEntity.ok()

                .cacheControl(
                        CacheControl.noStore()
                )

                .body(
                        ApiResponse.success(data)
                );
    }
}