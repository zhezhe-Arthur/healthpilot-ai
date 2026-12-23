package com.healthpilot.server.location.controller;

import com.healthpilot.server.auth.security.service
        .InternalServiceAuthenticator.InternalAuthenticationContext;

import com.healthpilot.server.common.ApiResponse;

import com.healthpilot.server.location.dto
        .InternalUserLocationResponse;

import com.healthpilot.server.location.service
        .UserLocationService;

import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;

import org.springframework.security.core.annotation
        .AuthenticationPrincipal;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * Python Agent 所在地内部查询接口。
 */
@RestController
public class InternalUserLocationController {

    private final UserLocationService userLocationService;

    public InternalUserLocationController(
            UserLocationService userLocationService
    ) {

        this.userLocationService = userLocationService;
    }

    @GetMapping("/internal/api/v1/user-location")
    public ResponseEntity<ApiResponse<InternalUserLocationResponse>>
    getUserLocation(

            @AuthenticationPrincipal
            InternalAuthenticationContext context

    ) {

        InternalUserLocationResponse response =
                InternalUserLocationResponse.from(

                        userLocationService.getMyLocation(
                                context.userId()
                        )
                );

        return ResponseEntity
                .ok()
                .cacheControl(CacheControl.noStore())
                .body(ApiResponse.success(response));
    }
}