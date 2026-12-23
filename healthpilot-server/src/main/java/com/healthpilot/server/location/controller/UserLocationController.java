
package com.healthpilot.server.location.controller;

import com.healthpilot.server.auth.security.AuthenticatedUser;
import com.healthpilot.server.common.ApiResponse;

import com.healthpilot.server.location.dto.UserLocationRequest;
import com.healthpilot.server.location.dto.UserLocationResponse;
import com.healthpilot.server.location.service.UserLocationService;

import jakarta.validation.Valid;

import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

/**
 * 当前用户所在地管理接口。
 */
@RestController
@RequestMapping("/api/v1/user-location")
public class UserLocationController {

    private final UserLocationService userLocationService;

    public UserLocationController(
            UserLocationService userLocationService
    ) {

        this.userLocationService = userLocationService;
    }

    /**
     * 查询当前用户所在地。
     */
    @GetMapping
    public ApiResponse<UserLocationResponse> getMyLocation(
            @AuthenticationPrincipal AuthenticatedUser currentUser
    ) {

        return ApiResponse.success(
                userLocationService.getMyLocation(
                        currentUser.id()
                )
        );
    }

    /**
     * 设置或更新当前用户所在地。
     */
    @PutMapping
    public ApiResponse<UserLocationResponse> setMyLocation(
            @AuthenticationPrincipal AuthenticatedUser currentUser,
            @Valid @RequestBody UserLocationRequest request
    ) {

        return ApiResponse.success(
                userLocationService.setMyLocation(
                        currentUser.id(),
                        request
                )
        );
    }
}
