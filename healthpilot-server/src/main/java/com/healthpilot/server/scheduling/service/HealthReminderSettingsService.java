package com.healthpilot.server.scheduling.service;

import com.healthpilot.server.scheduling.dto.HealthReminderSettingsResponse;
import com.healthpilot.server.scheduling.dto.UpdateHealthReminderSettingsRequest;
import com.healthpilot.server.scheduling.entity.HealthReminderSettingsEntity;
import com.healthpilot.server.scheduling.repository.HealthReminderSettingsRepository;

import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.util.Objects;

@Service
public class HealthReminderSettingsService {

    private final HealthReminderSettingsRepository settingsRepository;

    private final HealthTaskScheduleService scheduleService;

    public HealthReminderSettingsService(
            HealthReminderSettingsRepository settingsRepository,
            HealthTaskScheduleService scheduleService
    ) {

        this.settingsRepository = settingsRepository;
        this.scheduleService = scheduleService;
    }


    /**
     * 1. 查询当前用户提醒设置。
     */
    @Transactional(readOnly = true)
    public HealthReminderSettingsResponse getMySettings(
            Long userId
    ) {

        HealthReminderSettingsEntity settings =
                settingsRepository.findById(userId)
                        .orElseGet(() ->
                                new HealthReminderSettingsEntity(
                                        userId
                                )
                        );

        String effectiveTimezone =
                scheduleService.getEffectiveTimezone(
                        userId,
                        settings
                );

        return HealthReminderSettingsResponse.from(
                settings,
                effectiveTimezone
        );
    }


    /**
     * 2. 创建或更新用户提醒配置。
     */
    @Transactional
    public HealthReminderSettingsResponse updateMySettings(
            Long userId,
            UpdateHealthReminderSettingsRequest request
    ) {

        if (request == null
                || request.enabled() == null) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST,
                    "提醒配置请求不合法"
            );
        }

        // 串行化用户配置修改与任务生成。
        scheduleService.lockUser(userId);

        HealthReminderSettingsEntity settings =
                settingsRepository
                        .findForUpdate(userId)
                        .orElse(null);

        if (settings == null) {

            // 首次创建不能携带已有记录的版本号。
            if (request.version() != null) {

                throw new ResponseStatusException(
                        HttpStatus.CONFLICT,
                        "提醒配置不存在或已发生变化"
                );
            }

            settings =
                    new HealthReminderSettingsEntity(
                            userId
                    );

        } else {

            // 已存在记录必须检查客户端版本。
            if (!Objects.equals(
                    settings.getVersion(),
                    request.version()
            )) {

                throw new ResponseStatusException(
                        HttpStatus.CONFLICT,
                        "提醒配置版本已变化，请刷新后重试"
                );
            }
        }

        try {

            settings.updateSettings(
                    request.enabled(),
                    request.timezoneId(),
                    request.bodyTime(),
                    request.mentalTime(),
                    request.dietTime(),
                    request.sleepTime(),
                    request.goalTime()
            );

        } catch (IllegalArgumentException exception) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST,
                    "提醒配置参数不合法",
                    exception
            );
        }

        settings =
                settingsRepository.saveAndFlush(settings);

        // 设置更新成功后，同步尚未结束的任务。
        String effectiveTimezone =
                scheduleService.synchronizeUser(userId);

        return HealthReminderSettingsResponse.from(
                settings,
                effectiveTimezone
        );
    }
}