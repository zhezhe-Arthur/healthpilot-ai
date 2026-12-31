
package com.healthpilot.server.location.service;

import com.healthpilot.server.geo.dto.GeoRegionDetailResponse;
import com.healthpilot.server.geo.repository.GeoRegionRepository;
import com.healthpilot.server.geo.service.GeoRegionService;

import com.healthpilot.server.location.dto.UserLocationRequest;
import com.healthpilot.server.location.dto.UserLocationResponse;
import com.healthpilot.server.location.entity.UserLocationEntity;
import com.healthpilot.server.location.repository.UserLocationRepository;

import org.springframework.dao.OptimisticLockingFailureException;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.util.Optional;
import com.healthpilot.server.scheduling.service.HealthTaskScheduleService;

/**
 * 用户所在地管理服务。
 */
@Service
public class UserLocationService {

    private final UserLocationRepository userLocationRepository;

    private final GeoRegionRepository geoRegionRepository;

    private final GeoRegionService geoRegionService;

    private final HealthTaskScheduleService scheduleService;

    public UserLocationService(
            UserLocationRepository userLocationRepository,
            GeoRegionRepository geoRegionRepository,
            GeoRegionService geoRegionService,
            HealthTaskScheduleService scheduleService
    ) {
        this.userLocationRepository = userLocationRepository;
        this.geoRegionRepository = geoRegionRepository;
        this.geoRegionService = geoRegionService;
        this.scheduleService = scheduleService;
    }

    /**
     * 查询当前用户所在地。
     */
    @Transactional(readOnly = true)
    public UserLocationResponse getMyLocation(
            Long userId
    ) {

        validateUserId(userId);

        Optional<UserLocationEntity> optional =
                userLocationRepository.findById(userId);

        if (optional.isEmpty()) {

            return UserLocationResponse.notConfigured();
        }

        UserLocationEntity entity = optional.get();

        return buildResponse(entity);
    }

    /**
     * 设置或更新当前用户所在地。
     */
    @Transactional
    public UserLocationResponse setMyLocation(
            Long userId,
            UserLocationRequest request
    ) {

        validateUserId(userId);

        if (request == null) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST,
                    "所在地请求不能为空"
            );
        }

        scheduleService.lockUser(userId);
        Long regionId = request.regionId();

        // 校验目标区域是否允许选择。
        validateSelectableRegion(regionId);

        // 提前构建完整区域详情。
        GeoRegionDetailResponse location =
                geoRegionService.getRegionDetail(regionId);

        // 查询用户是否已经设置所在地。
        Optional<UserLocationEntity> optional =
                userLocationRepository.findForUpdate(userId);

        UserLocationEntity entity;

        if (optional.isPresent()) {

            // 已存在：更新所在地。
            entity = optional.get();

            entity.confirmLocation(regionId);

        } else {

            // 不存在：首次设置所在地。
            entity = new UserLocationEntity(
                    userId,
                    regionId
            );
        }

        UserLocationEntity saved;

        try {

            saved = userLocationRepository.saveAndFlush(
                    entity
            );

        } catch (OptimisticLockingFailureException exception) {

            throw new ResponseStatusException(
                    HttpStatus.CONFLICT,
                    "所在地已被其他请求修改，请重新获取后提交",
                    exception
            );

        } catch (DataIntegrityViolationException exception) {

            // 首次设置时，并发插入可能触发主键冲突。
            // 其他数据库完整性错误同样不能当作保存成功。
            throw new ResponseStatusException(
                    HttpStatus.CONFLICT,
                    "所在地保存发生数据冲突，请重新获取后提交",
                    exception
            );
        }
        // 所在地发生变化后，重新计算提醒任务的有效时区。
        scheduleService.synchronizeUser(userId);
        return UserLocationResponse.from(
                saved,
                location
        );
    }

    /**
     * 校验目标地理区域。
     */
    private void validateSelectableRegion(
            Long regionId
    ) {

        if (regionId == null || regionId <= 0) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST,
                    "地理区域 ID 必须大于 0"
            );
        }

        geoRegionRepository
                .findByIdAndEnabledTrueAndSelectableTrue(
                        regionId
                )
                .orElseThrow(
                        () -> new ResponseStatusException(
                                HttpStatus.BAD_REQUEST,
                                "地理区域不存在、已停用或不可选择"
                        )
                );
    }

    /**
     * 构建用户所在地响应。
     *
     * 历史区域停用时保留原始用户记录，
     * 但不再将其作为有效所在地返回。
     */
    private UserLocationResponse buildResponse(
            UserLocationEntity entity
    ) {

        Long regionId = entity.getRegionId();

        boolean available =
                geoRegionRepository
                        .findByIdAndEnabledTrueAndSelectableTrue(
                                regionId
                        )
                        .isPresent();

        if (!available) {

            return UserLocationResponse.from(
                    entity,
                    null
            );
        }

        GeoRegionDetailResponse location =
                geoRegionService.getRegionDetail(regionId);

        return UserLocationResponse.from(
                entity,
                location
        );
    }

    /**
     * 校验当前认证用户 ID。
     */
    private void validateUserId(Long userId) {

        if (userId == null || userId <= 0) {

            throw new ResponseStatusException(
                    HttpStatus.UNAUTHORIZED,
                    "无效的用户身份"
            );
        }
    }
}
