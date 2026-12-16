package com.healthpilot.server.healthprofile.controller;

import com.healthpilot.server.auth.security.service
        .InternalServiceAuthenticator.InternalAuthenticationContext;

import com.healthpilot.server.common.ApiResponse;

import com.healthpilot.server.healthprofile.dto.HealthProfileResponse;
import com.healthpilot.server.healthprofile.service.HealthProfileService;

import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;

import org.springframework.security.core.annotation.AuthenticationPrincipal;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;


/**
 * 内部服务健康画像接口。
 *
 * 仅允许经过服务认证和用户委托授权的请求访问。
 */
@RestController
@RequestMapping("/internal/api/v1/health-profile")
public class InternalHealthProfileController {

    private final HealthProfileService healthProfileService;


    public InternalHealthProfileController(
            HealthProfileService healthProfileService
    ) {

        this.healthProfileService = healthProfileService;
    }


    /**
     * 查询当前委托用户的健康画像。
     */
    @GetMapping
    public ResponseEntity<ApiResponse<HealthProfileResponse>> getProfile(

            @AuthenticationPrincipal
            InternalAuthenticationContext context

    ) {

        // 1. 从可信认证上下文获取用户ID
        Long userId = context.userId();

        // 2. 复用已有健康画像业务服务
        HealthProfileResponse profile =
                healthProfileService.getMyProfile(
                        userId
                );

        // 3. 返回业务数据，禁止HTTP缓存
        return ResponseEntity.ok()

                .cacheControl(
                        CacheControl.noStore()
                )

                .body(
                        ApiResponse.success(profile)
                );
    }
}