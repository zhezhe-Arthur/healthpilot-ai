package com.healthpilot.server.scheduling.controller;

import com.healthpilot.server.auth.security.AuthenticatedUser;
import com.healthpilot.server.common.ApiResponse;

import com.healthpilot.server.scheduling.dto.HealthNotificationResponse;
import com.healthpilot.server.scheduling.dto.HealthNotificationPageResponse;
import com.healthpilot.server.scheduling.dto.UnreadCountResponse;
import com.healthpilot.server.scheduling.dto.MarkAllReadResponse;

import com.healthpilot.server.scheduling.service.HealthNotificationService;

import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;

import org.springframework.security.core.annotation.AuthenticationPrincipal;

import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/health-notifications")
public class HealthNotificationController {

    private final HealthNotificationService
            notificationService;


    public HealthNotificationController(
            HealthNotificationService notificationService
    ) {

        this.notificationService =
                notificationService;
    }


    /**
     * 1. 查询当前用户通知列表。
     */
    @GetMapping
    public ResponseEntity<ApiResponse<HealthNotificationPageResponse>>
    listNotifications(

            @AuthenticationPrincipal
            AuthenticatedUser currentUser,

            @RequestParam(
                    name = "beforeId",
                    required = false
            )
            Long beforeId,

            @RequestParam(
                    name = "unreadOnly",
                    defaultValue = "false"
            )
            boolean unreadOnly,

            @RequestParam(
                    name = "limit",
                    defaultValue = "20"
            )
            int limit
    ) {

        return success(

                notificationService.listNotifications(

                        currentUser.id(),

                        beforeId,

                        unreadOnly,

                        limit
                )
        );
    }


    /**
     * 2. 查询未读数量。
     */
    @GetMapping("/unread-count")
    public ResponseEntity<ApiResponse<UnreadCountResponse>>
    getUnreadCount(

            @AuthenticationPrincipal
            AuthenticatedUser currentUser
    ) {

        return success(

                notificationService.getUnreadCount(
                        currentUser.id()
                )
        );
    }


    /**
     * 3. 单条通知标记已读。
     */
    @PatchMapping("/{notificationId}/read")
    public ResponseEntity<ApiResponse<HealthNotificationResponse>>
    markRead(

            @AuthenticationPrincipal
            AuthenticatedUser currentUser,

            @PathVariable("notificationId")
            Long notificationId
    ) {

        return success(

                notificationService.markRead(

                        currentUser.id(),

                        notificationId
                )
        );
    }


    /**
     * 4. 批量标记已读。
     */
    @PatchMapping("/read-all")
    public ResponseEntity<ApiResponse<MarkAllReadResponse>>
    markAllRead(

            @AuthenticationPrincipal
            AuthenticatedUser currentUser,

            @RequestParam("throughId")
            Long throughId
    ) {

        return success(

                notificationService.markAllRead(

                        currentUser.id(),

                        throughId
                )
        );
    }


    /**
     * 5. 统一成功响应。
     */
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