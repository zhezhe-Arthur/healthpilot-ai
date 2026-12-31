package com.healthpilot.server.scheduling.service;

import com.healthpilot.server.scheduling.dto.HealthNotificationResponse;
import com.healthpilot.server.scheduling.dto.HealthNotificationPageResponse;
import com.healthpilot.server.scheduling.dto.UnreadCountResponse;
import com.healthpilot.server.scheduling.dto.MarkAllReadResponse;

import com.healthpilot.server.scheduling.entity.HealthNotificationEntity;
import com.healthpilot.server.scheduling.repository.HealthNotificationRepository;

import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.data.domain.PageRequest;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.time.Clock;
import java.time.LocalDateTime;
import java.time.ZoneOffset;
import java.time.temporal.ChronoUnit;

import java.util.List;

@Service
public class HealthNotificationService {

    // 单次查询允许的最大数量
    private static final int MAX_LIMIT = 100;

    private final HealthNotificationRepository
            notificationRepository;

    private final Clock clock;


    public HealthNotificationService(
            HealthNotificationRepository notificationRepository,

            @Qualifier("healthSchedulingClock")
            Clock clock
    ) {

        this.notificationRepository =
                notificationRepository;

        this.clock = clock;
    }


    /**
     * 1. 分页查询当前用户通知。
     */
    @Transactional(readOnly = true)
    public HealthNotificationPageResponse listNotifications(

            Long userId,

            Long beforeId,

            boolean unreadOnly,

            int limit
    ) {

        validateUserId(userId);

        if (beforeId != null && beforeId <= 0) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST,
                    "通知分页游标不合法"
            );
        }

        if (limit <= 0 || limit > MAX_LIMIT) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST,
                    "通知查询数量必须在1到100之间"
            );
        }

        // 多查询一条，用于判断是否存在下一页。
        List<HealthNotificationEntity> entities =
                notificationRepository
                        .findOwnedNotifications(

                                userId,

                                beforeId,

                                unreadOnly,

                                PageRequest.of(
                                        0,
                                        limit + 1
                                )
                        );

        boolean hasNext =
                entities.size() > limit;

        List<HealthNotificationResponse> notifications =
                entities.stream()

                        .limit(limit)

                        .map(
                                HealthNotificationResponse::from
                        )

                        .toList();

        String nextBeforeId = null;

        if (hasNext) {

            nextBeforeId =
                    notifications.get(
                            notifications.size() - 1
                    ).id();
        }

        long unreadCount =
                notificationRepository
                        .countUnreadByUserId(
                                userId
                        );

        return new HealthNotificationPageResponse(

                notifications,

                hasNext,

                nextBeforeId,

                unreadCount
        );
    }


    /**
     * 2. 查询未读通知数量。
     */
    @Transactional(readOnly = true)
    public UnreadCountResponse getUnreadCount(
            Long userId
    ) {

        validateUserId(userId);

        return new UnreadCountResponse(

                notificationRepository
                        .countUnreadByUserId(
                                userId
                        )
        );
    }


    /**
     * 3. 标记单条通知为已读。
     */
    @Transactional
    public HealthNotificationResponse markRead(
            Long userId,

            Long notificationId
    ) {

        validateUserId(userId);

        if (notificationId == null
                || notificationId <= 0) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST,
                    "通知 ID 不合法"
            );
        }

        // 查询时直接校验用户归属。
        HealthNotificationEntity notification =
                notificationRepository
                        .findOwnedForUpdate(

                                userId,

                                notificationId
                        )
                        .orElseThrow(() ->
                                new ResponseStatusException(
                                        HttpStatus.NOT_FOUND,
                                        "通知不存在"
                                )
                        );

        // 重复标记已读，不改变首次阅读时间。
        if (notification.getReadAt() == null) {

            notification.markRead(
                    nowUtc()
            );

            notificationRepository.saveAndFlush(
                    notification
            );
        }

        return HealthNotificationResponse.from(
                notification
        );
    }


    /**
     * 4. 批量标记已读。
     */
    @Transactional
    public MarkAllReadResponse markAllRead(
            Long userId,

            Long throughId
    ) {

        validateUserId(userId);

        if (throughId == null
                || throughId <= 0) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST,
                    "已读截止通知 ID 不合法"
            );
        }

        int updatedCount =
                notificationRepository.markAllRead(

                        userId,

                        throughId,

                        nowUtc()
                );

        long unreadCount =
                notificationRepository
                        .countUnreadByUserId(
                                userId
                        );

        return new MarkAllReadResponse(

                updatedCount,

                unreadCount
        );
    }


    /**
     * 5. 验证用户身份。
     */
    private void validateUserId(
            Long userId
    ) {

        if (userId == null || userId <= 0) {

            throw new ResponseStatusException(
                    HttpStatus.UNAUTHORIZED,
                    "用户身份不合法"
            );
        }
    }


    /**
     * 6. 获取 UTC 时间。
     *
     * 精度统一到 MySQL DATETIME(6)。
     */
    private LocalDateTime nowUtc() {

        return LocalDateTime.ofInstant(

                clock.instant()
                        .truncatedTo(
                                ChronoUnit.MICROS
                        ),

                ZoneOffset.UTC
        );
    }
}