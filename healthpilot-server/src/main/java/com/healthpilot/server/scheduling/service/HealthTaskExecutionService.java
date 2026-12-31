package com.healthpilot.server.scheduling.service;

import com.healthpilot.server.healthplan.entity.HealthPlanEntity;
import com.healthpilot.server.healthplan.entity.HealthPlanItemEntity;
import com.healthpilot.server.healthplan.repository.HealthPlanRepository;
import com.healthpilot.server.healthplan.repository.HealthPlanItemRepository;

import com.healthpilot.server.location.dto.InternalUserLocationResponse;
import com.healthpilot.server.location.dto.UserLocationResponse;
import com.healthpilot.server.location.service.UserLocationService;

import com.healthpilot.server.scheduling.dto.HealthTaskClaim;
import com.healthpilot.server.scheduling.entity.HealthReminderSettingsEntity;
import com.healthpilot.server.scheduling.entity.HealthTaskScheduleEntity;
import com.healthpilot.server.scheduling.entity.HealthNotificationEntity;

import com.healthpilot.server.scheduling.enums.HealthReminderCategory;
import com.healthpilot.server.scheduling.enums.HealthTaskScheduleStatus;

import com.healthpilot.server.scheduling.repository.HealthTaskScheduleRepository;
import com.healthpilot.server.scheduling.repository.HealthReminderSettingsRepository;
import com.healthpilot.server.scheduling.repository.HealthNotificationRepository;

import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import java.time.Clock;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.ZoneOffset;

import java.util.Optional;
import java.util.Objects;

@Service
public class HealthTaskExecutionService {

    private final HealthTaskScheduleRepository scheduleRepository;
    private final HealthNotificationRepository notificationRepository;

    private final HealthReminderSettingsRepository settingsRepository;

    private final HealthPlanRepository planRepository;
    private final HealthPlanItemRepository itemRepository;

    private final UserLocationService locationService;
    private final HealthTaskScheduleService scheduleService;

    private final Clock clock;

    public HealthTaskExecutionService(
            HealthTaskScheduleRepository scheduleRepository,
            HealthNotificationRepository notificationRepository,
            HealthReminderSettingsRepository settingsRepository,
            HealthPlanRepository planRepository,
            HealthPlanItemRepository itemRepository,
            UserLocationService locationService,
            HealthTaskScheduleService scheduleService,
            @Qualifier("healthSchedulingClock") Clock clock
    ) {

        this.scheduleRepository = scheduleRepository;
        this.notificationRepository = notificationRepository;

        this.settingsRepository = settingsRepository;

        this.planRepository = planRepository;
        this.itemRepository = itemRepository;

        this.locationService = locationService;
        this.scheduleService = scheduleService;

        this.clock = clock;
    }


    /**
     * 1. 所在地快照。
     */
    public record LocationSnapshot(

            Long regionId,

            Long version,

            InternalUserLocationResponse.Location location

    ) {
    }


    /**
     * 2. 任务执行上下文。
     */
    public record ExecutionContext(

            HealthTaskClaim claim,

            Long userId,

            Long planId,

            Long planVersion,

            Long planItemId,

            LocalDate scheduledDate,

            HealthReminderCategory category,

            String title,

            String description,

            boolean environmentRequired,

            LocationSnapshot location

    ) {
    }


    /**
     * 3. 获取任务执行快照。
     *
     * 短事务，只读取业务数据。
     */
    @Transactional(
            readOnly = true,
            propagation = Propagation.REQUIRES_NEW
    )
    public Optional<ExecutionContext> prepare(
            HealthTaskClaim claim
    ) {

        HealthTaskScheduleEntity task =
                scheduleRepository
                        .findById(claim.scheduleId())
                        .orElse(null);

        if (!isLiveClaim(
                task,
                claim,
                nowUtc()
        )) {

            return Optional.empty();
        }

        HealthPlanItemEntity item =
                itemRepository
                        .findById(task.getPlanItemId())
                        .orElseThrow();

        HealthPlanEntity plan =
                planRepository
                        .findById(item.getPlanId())
                        .orElseThrow();

        if (!"CONFIRMED".equals(
                plan.getStatus()
        )) {

            throw new IllegalStateException(
                    "任务关联计划不是正式计划"
            );
        }

        HealthReminderCategory category =
                HealthReminderCategory.valueOf(
                        item.getCategory()
                );

        boolean environmentRequired =
                category == HealthReminderCategory.BODY
                        || category == HealthReminderCategory.MENTAL;

        LocationSnapshot location =
                environmentRequired

                        ? loadLocation(plan.getUserId())

                        : null;

        return Optional.of(
                new ExecutionContext(

                        claim,

                        plan.getUserId(),

                        plan.getId(),

                        plan.getVersion(),

                        item.getId(),

                        task.getScheduledDate(),

                        category,

                        item.getTitle(),

                        item.getDescription(),

                        environmentRequired,

                        location
                )
        );
    }


    /**
     * 4. 保存通知并标记任务完成。
     *
     * 通知与任务状态在同一个事务提交。
     */
    @Transactional(
            propagation = Propagation.REQUIRES_NEW
    )
    public boolean complete(
            ExecutionContext context,

            HealthNotificationComposer.NotificationDraft draft
    ) {

        // 用户级锁必须先于任务锁取得。
        scheduleService.lockUser(
                context.userId()
        );

        HealthTaskClaim claim =
                context.claim();

        HealthTaskScheduleEntity task =
                scheduleRepository
                        .findForUpdate(
                                claim.scheduleId()
                        )
                        .orElse(null);

        LocalDateTime now = nowUtc();

        // 任务已经被其他线程接管或者重新配置。
        if (!isLiveClaim(
                task,
                claim,
                now
        )) {

            return false;
        }

        // 5. 核对关联计划及任务
        HealthPlanItemEntity item =
                itemRepository
                        .findById(task.getPlanItemId())
                        .orElseThrow();

        HealthPlanEntity plan =
                planRepository
                        .findById(item.getPlanId())
                        .orElseThrow();

        if (!Objects.equals(
                plan.getUserId(),
                context.userId()
        )

                || !Objects.equals(
                plan.getId(),
                context.planId()
        )

                || !Objects.equals(
                item.getId(),
                context.planItemId()
        )

                || !Objects.equals(
                task.getScheduledDate(),
                context.scheduledDate()
        )) {

            throw new IllegalStateException(
                    "健康任务归属发生变化"
            );
        }

        if (!"CONFIRMED".equals(
                plan.getStatus()
        )) {

            task.cancel();

            return false;
        }

        if (!Objects.equals(
                plan.getVersion(),
                context.planVersion()
        )

                || !Objects.equals(
                item.getCategory(),
                context.category().name()
        )

                || !Objects.equals(
                item.getTitle(),
                context.title()
        )

                || !Objects.equals(
                item.getDescription(),
                context.description()
        )) {

            throw new IllegalStateException(
                    "正式计划执行内容发生变化"
            );
        }

        // 6. 核对当前提醒设置
        HealthReminderSettingsEntity settings =
                settingsRepository
                        .findById(context.userId())
                        .orElseGet(() ->
                                new HealthReminderSettingsEntity(
                                        context.userId()
                                )
                        );

        var reminderTime =
                settings.getReminderTime(
                        context.category()
                );

        if (reminderTime == null) {

            task.disable();

            return false;
        }

        String effectiveTimezone =
                scheduleService.getEffectiveTimezone(
                        context.userId(),
                        settings
                );

        if (effectiveTimezone == null) {

            task.markWaitingConfiguration();

            return false;
        }

        if (!Objects.equals(
                reminderTime,
                task.getScheduledTime()
        )

                || !Objects.equals(
                effectiveTimezone,
                task.getTimezoneId()
        )) {

            throw new IllegalStateException(
                    "提醒配置已经发生变化"
            );
        }

        // 7. 核对环境查询期间所在地是否发生变化
        if (context.environmentRequired()) {

            LocationSnapshot currentLocation =
                    loadLocation(
                            context.userId()
                    );

            if (!Objects.equals(
                    currentLocation,
                    context.location()
            )) {

                // 由上一阶段的失败重试机制重新查询。
                throw new IllegalStateException(
                        "环境查询期间所在地发生变化"
                );
            }
        }

        // 8. 再次校验领取凭证和截止时间
        now = nowUtc();

        if (!isLiveClaim(task, claim, now)) {

            return false;
        }

        task.requireLiveClaim(
                claim.claimToken(),
                now
        );

        // 9. 创建通知
        HealthNotificationEntity notification =
                new HealthNotificationEntity(

                        task.getId(),

                        draft.type(),

                        draft.title(),

                        draft.content(),

                        now
                );

        notificationRepository.saveAndFlush(
                notification
        );

        // 10. 通知入库后标记任务成功
        task.markNotified(
                claim.claimToken(),
                nowUtc()
        );

        scheduleRepository.saveAndFlush(
                task
        );

        return true;
    }


    /**
     * 11. 读取可信所在地。
     */
    private LocationSnapshot loadLocation(
            Long userId
    ) {

        UserLocationResponse response =
                locationService.getMyLocation(
                        userId
                );

        InternalUserLocationResponse internal =
                InternalUserLocationResponse.from(
                        response
                );

        return new LocationSnapshot(

                response.regionId(),

                response.version(),

                internal.location()
        );
    }


    /**
     * 12. 检查领取凭证是否仍然有效。
     */
    private boolean isLiveClaim(
            HealthTaskScheduleEntity task,
            HealthTaskClaim claim,
            LocalDateTime now
    ) {

        return task != null

                && task.getStatus()
                == HealthTaskScheduleStatus.PROCESSING

                && Objects.equals(
                task.getClaimToken(),
                claim.claimToken()
        )

                && task.getLeaseExpiresAtUtc() != null

                && task.getLeaseExpiresAtUtc()
                .isAfter(now)

                && task.getExpiresAtUtc() != null

                && task.getExpiresAtUtc()
                .isAfter(now);
    }


    /**
     * 13. UTC 时间。
     */
    private LocalDateTime nowUtc() {

        return LocalDateTime.ofInstant(
                clock.instant(),
                ZoneOffset.UTC
        );
    }
}