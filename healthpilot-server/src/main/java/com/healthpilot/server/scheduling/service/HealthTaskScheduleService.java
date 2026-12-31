package com.healthpilot.server.scheduling.service;

import com.healthpilot.server.geo.entity.GeoRegionEntity;
import com.healthpilot.server.geo.repository.GeoRegionRepository;

import com.healthpilot.server.healthplan.entity.HealthPlanEntity;
import com.healthpilot.server.healthplan.entity.HealthPlanItemEntity;
import com.healthpilot.server.healthplan.repository.HealthPlanRepository;
import com.healthpilot.server.healthplan.repository.HealthPlanItemRepository;

import com.healthpilot.server.location.entity.UserLocationEntity;
import com.healthpilot.server.location.repository.UserLocationRepository;

import com.healthpilot.server.scheduling.entity.HealthReminderSettingsEntity;
import com.healthpilot.server.scheduling.entity.HealthTaskScheduleEntity;
import com.healthpilot.server.scheduling.enums.HealthReminderCategory;
import com.healthpilot.server.scheduling.repository.HealthReminderSettingsRepository;
import com.healthpilot.server.scheduling.repository.HealthTaskScheduleRepository;

import com.healthpilot.server.user.repository.UserRepository;

import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.time.*;
import java.time.temporal.ChronoUnit;
import java.time.temporal.TemporalAdjusters;
import java.util.*;

@Service
public class HealthTaskScheduleService {

    // 1. 允许延迟提醒的最大时间
    private static final Duration REMINDER_GRACE_PERIOD =
            Duration.ofMinutes(30);

    private final HealthTaskScheduleRepository scheduleRepository;
    private final HealthReminderSettingsRepository settingsRepository;

    private final HealthPlanRepository planRepository;
    private final HealthPlanItemRepository itemRepository;

    private final UserLocationRepository locationRepository;
    private final GeoRegionRepository geoRegionRepository;
    private final UserRepository userRepository;

    private final Clock clock;

    public HealthTaskScheduleService(
            HealthTaskScheduleRepository scheduleRepository,
            HealthReminderSettingsRepository settingsRepository,
            HealthPlanRepository planRepository,
            HealthPlanItemRepository itemRepository,
            UserLocationRepository locationRepository,
            GeoRegionRepository geoRegionRepository,
            UserRepository userRepository,
            @Qualifier("healthSchedulingClock") Clock clock
    ) {

        this.scheduleRepository = scheduleRepository;
        this.settingsRepository = settingsRepository;

        this.planRepository = planRepository;
        this.itemRepository = itemRepository;

        this.locationRepository = locationRepository;
        this.geoRegionRepository = geoRegionRepository;
        this.userRepository = userRepository;

        this.clock = clock;
    }


    /**
     * 2. 获取用户级业务锁。
     *
     * 必须在已有数据库事务中执行。
     */
    @Transactional(propagation = Propagation.MANDATORY)
    public void lockUser(Long userId) {

        if (userId == null || userId <= 0) {

            throw new ResponseStatusException(
                    HttpStatus.UNAUTHORIZED,
                    "无效的用户身份"
            );
        }

        userRepository.findForUpdate(userId)
                .orElseThrow(() ->
                        new ResponseStatusException(
                                HttpStatus.NOT_FOUND,
                                "用户不存在"
                        )
                );
    }


    /**
     * 3. 正式计划确认后生成调度任务。
     *
     * 与计划确认处于同一个事务。
     */
    @Transactional(propagation = Propagation.MANDATORY)
    public void synchronizeConfirmedPlan(
            HealthPlanEntity plan,
            List<HealthPlanItemEntity> items
    ) {

        if (plan == null
                || plan.getId() == null
                || !"CONFIRMED".equals(plan.getStatus())) {

            throw new IllegalArgumentException(
                    "只有已持久化的正式计划可以生成调度任务"
            );
        }

        lockUser(plan.getUserId());

        HealthReminderSettingsEntity settings =
                loadSettingsForUpdate(plan.getUserId());

        ZoneId zoneId = resolveTimezone(
                plan.getUserId(),
                settings,
                true
        );

        Instant now = currentInstant();

        synchronizePlan(
                plan,
                items,
                settings,
                zoneId,
                now
        );
    }


    /**
     * 4. 同步用户当前及未来的正式计划。
     *
     * 提醒配置、所在地变化时调用。
     * 后续也可以用于历史正式计划的补充初始化。
     */
    @Transactional
    public String synchronizeUser(Long userId) {

        lockUser(userId);

        HealthReminderSettingsEntity settings =
                loadSettingsForUpdate(userId);

        ZoneId zoneId = resolveTimezone(
                userId,
                settings,
                true
        );

        Instant now = currentInstant();

        // 采用保守时间范围，避免跨时区时遗漏上一周任务。
        LocalDate earliestWeek =
                LocalDate.ofInstant(now, ZoneOffset.UTC)
                        .minusDays(1)
                        .with(
                                TemporalAdjusters.previousOrSame(
                                        DayOfWeek.MONDAY
                                )
                        );

        List<HealthPlanEntity> plans =
                planRepository.findConfirmedForScheduling(
                        userId,
                        earliestWeek
                );

        for (HealthPlanEntity plan : plans) {

            List<HealthPlanItemEntity> items =
                    itemRepository
                            .findByPlanIdOrderBySortOrderAscIdAsc(
                                    plan.getId()
                            );

            synchronizePlan(
                    plan,
                    items,
                    settings,
                    zoneId,
                    now
            );
        }

        return zoneId == null
                ? null
                : zoneId.getId();
    }


    /**
     * 5. 同步单个正式计划。
     */
    private void synchronizePlan(
            HealthPlanEntity plan,
            List<HealthPlanItemEntity> items,
            HealthReminderSettingsEntity settings,
            ZoneId zoneId,
            Instant now
    ) {

        List<HealthTaskScheduleEntity> existingSchedules =
                scheduleRepository.findForUpdateByPlanId(
                        plan.getId()
                );

        Map<ItemDate, HealthTaskScheduleEntity> existingMap =
                new HashMap<>();

        for (HealthTaskScheduleEntity schedule
                : existingSchedules) {

            ItemDate key = new ItemDate(
                    schedule.getPlanItemId(),
                    schedule.getScheduledDate()
            );

            existingMap.put(key, schedule);
        }

        List<HealthTaskScheduleEntity> changed =
                new ArrayList<>();

        // 没有时区时不能假定用户所在位置。
        // UTC 日期减一天仅作为历史日期排除边界。
        LocalDate today = zoneId == null
                ? LocalDate.ofInstant(now, ZoneOffset.UTC)
                  .minusDays(1)
                : LocalDate.ofInstant(now, zoneId);

        for (HealthPlanItemEntity item : items) {

            if (item.getId() == null
                    || !Objects.equals(
                    item.getPlanId(),
                    plan.getId()
            )) {

                throw new IllegalStateException(
                        "计划任务归属不合法"
                );
            }

            HealthReminderCategory category =
                    HealthReminderCategory.valueOf(
                            item.getCategory()
                    );

            LocalTime reminderTime =
                    settings.getReminderTime(category);

            Set<Integer> weekdays =
                    parseWeekdays(
                            item.getScheduledWeekdays()
                    );

            for (Integer weekday : weekdays) {

                LocalDate scheduledDate =
                        plan.getWeekStartDate()
                                .plusDays(weekday - 1L);

                ItemDate key = new ItemDate(
                        item.getId(),
                        scheduledDate
                );

                HealthTaskScheduleEntity schedule =
                        existingMap.get(key);

                if (schedule == null) {

                    // 不为过去的日期补建任务。
                    if (scheduledDate.isBefore(today)) {
                        continue;
                    }

                    schedule =
                            new HealthTaskScheduleEntity(
                                    item.getId(),
                                    scheduledDate
                            );
                }

                // 已终止任务不能被配置同步重新激活。
                if (schedule.getStatus().isTerminal()) {

                    continue;
                }

                if (!schedule.expireBeforeReschedule(today, toUtc(now))) {
                    configureSchedule(schedule, reminderTime, zoneId, now);
                }

                changed.add(schedule);
            }
        }

        if (!changed.isEmpty()) {

            scheduleRepository.saveAllAndFlush(changed);
        }
    }


    /**
     * 6. 配置单条调度任务。
     */
    private void configureSchedule(
            HealthTaskScheduleEntity schedule,
            LocalTime reminderTime,
            ZoneId zoneId,
            Instant now
    ) {

        // 总开关关闭或对应分类未设置提醒时间。
        if (reminderTime == null) {

            schedule.disable();
            return;
        }

        // 用户尚无有效时区。
        if (zoneId == null) {

            schedule.markWaitingConfiguration();
            return;
        }

        LocalDate date =
                schedule.getScheduledDate();

        ZonedDateTime localScheduledTime =
                date.atTime(reminderTime)
                        .atZone(zoneId);

        // 极少数时区规则可能跳过整个自然日。
        // 不允许将这种任务自动移动到其他日期。
        if (!date.equals(
                localScheduledTime.toLocalDate()
        )) {

            schedule.markWaitingConfiguration();
            return;
        }

        Instant scheduledInstant =
                localScheduledTime.toInstant();

        Instant graceDeadline =
                scheduledInstant.plus(
                        REMINDER_GRACE_PERIOD
                );

        // 不允许提醒跨到下一个自然日。
        Instant nextDayStart =
                date.plusDays(1)
                        .atStartOfDay(zoneId)
                        .toInstant();

        Instant expiresInstant =
                graceDeadline.isBefore(nextDayStart)
                        ? graceDeadline
                        : nextDayStart;

        schedule.configure(
                reminderTime,
                zoneId.getId(),
                toUtc(scheduledInstant),
                toUtc(expiresInstant),
                toUtc(now)
        );
    }


    /**
     * 7. 读取提醒设置。
     *
     * 没有设置记录时使用默认配置，
     * 不主动创建数据库记录。
     */
    private HealthReminderSettingsEntity loadSettingsForUpdate(
            Long userId
    ) {

        return settingsRepository
                .findForUpdate(userId)
                .orElseGet(() ->
                        new HealthReminderSettingsEntity(
                                userId
                        )
                );
    }


    /**
     * 8. 对外提供只读有效时区查询。
     */
    @Transactional(readOnly = true)
    public String getEffectiveTimezone(
            Long userId,
            HealthReminderSettingsEntity settings
    ) {

        ZoneId zoneId = resolveTimezone(
                userId,
                settings,
                false
        );

        return zoneId == null
                ? null
                : zoneId.getId();
    }


    /**
     * 9. 解析本地时区。
     *
     * 优先级：
     * 用户手动配置 > 用户已确认所在地。
     */
    private ZoneId resolveTimezone(
            Long userId,
            HealthReminderSettingsEntity settings,
            boolean forUpdate
    ) {

        String configuredTimezone =
                settings.getTimezoneId();

        if (configuredTimezone != null) {

            return parseTimezone(configuredTimezone);
        }

        Optional<UserLocationEntity> location =
                forUpdate
                        ? locationRepository.findForUpdate(userId)
                        : locationRepository.findById(userId);

        if (location.isEmpty()) {

            return null;
        }

        return geoRegionRepository
                .findByIdAndEnabledTrueAndSelectableTrue(
                        location.get().getRegionId()
                )
                .map(GeoRegionEntity::getTimezone)
                .map(this::parseTimezone)
                .orElse(null);
    }


    /**
     * 10. 解析 IANA 时区。
     */
    private ZoneId parseTimezone(String timezoneId) {

        if (timezoneId == null
                || !ZoneId.getAvailableZoneIds()
                .contains(timezoneId)) {

            return null;
        }

        return ZoneId.of(timezoneId);
    }


    /**
     * 11. 解析执行星期。
     *
     * 1=星期一，7=星期日。
     */
    private Set<Integer> parseWeekdays(String value) {

        if (value == null
                || !value.matches("^[1-7](,[1-7]){0,6}$")) {

            throw new IllegalStateException(
                    "计划执行星期格式不合法"
            );
        }

        Set<Integer> result = new TreeSet<>();

        for (String part : value.split(",")) {

            if (!result.add(Integer.parseInt(part))) {

                throw new IllegalStateException(
                        "计划执行星期重复"
                );
            }
        }

        return result;
    }


    /**
     * 12. 时间工具。
     */
    private Instant currentInstant() {

        return clock.instant()
                .truncatedTo(ChronoUnit.MICROS);
    }

    private LocalDateTime toUtc(Instant instant) {

        return LocalDateTime.ofInstant(
                instant,
                ZoneOffset.UTC
        );
    }


    /**
     * 13. 任务唯一业务标识。
     */
    private record ItemDate(
            Long planItemId,
            LocalDate scheduledDate
    ) {
    }
}
