package com.healthpilot.server.memory.service;

import com.healthpilot.server.memory.dto.*;
import com.healthpilot.server.memory.entity.UserMemoryEntity;
import com.healthpilot.server.memory.enums.MemoryCategory;
import com.healthpilot.server.memory.enums.MemoryStatus;
import com.healthpilot.server.memory.repository.UserMemoryRepository;

import jakarta.validation.Validator;

import org.springframework.dao.DataIntegrityViolationException;

import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Slice;

import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.time.LocalDateTime;
import java.time.ZoneOffset;
import java.time.temporal.ChronoUnit;

import java.util.Objects;
import java.util.Optional;
import java.util.Locale;
import org.springframework.transaction.annotation.Propagation;

/**
 * 用户长期记忆管理服务。
 *
 * 写入方法只能由明确的用户操作，
 * 或已经完成授权的人工决策执行器调用。
 */
@Service
public class MemoryService {

    private final UserMemoryRepository memoryRepository;

    private final Validator validator;

    public MemoryService(
            UserMemoryRepository memoryRepository,
            Validator validator
    ) {

        this.memoryRepository = memoryRepository;
        this.validator = validator;
    }

    /**
     * 1. 创建已经获得用户确认的长期记忆。
     */
    @Transactional
    public UserMemoryResponse createConfirmed(
            Long userId,
            CreateUserMemoryRequest request
    ) {

        validateUserId(userId);
        validateRequest(request);

        String memoryKey = request.memoryKey();

        // 防止重复创建已有记忆
        if (memoryRepository.existsByUserIdAndMemoryKey(
                userId,
                memoryKey
        )) {

            throw conflict("该记忆已经存在");
        }

        UserMemoryEntity memory = new UserMemoryEntity(

                userId,

                request.category(),

                memoryKey,

                request.content().strip(),

                request.source(),

                request.observedDate(),

                nowUtc()
        );

        try {

            UserMemoryEntity saved =
                    memoryRepository.saveAndFlush(memory);

            return UserMemoryResponse.from(saved);

        } catch (DataIntegrityViolationException exception) {

            // 只转换已知的记忆唯一键冲突
            if (isDuplicateMemoryKey(exception)) {

                throw conflict("该记忆已经存在");
            }

            throw exception;
        }
    }

    /**
     * 2. 查询当前用户指定记忆。
     */
    @Transactional(readOnly = true)
    public UserMemoryResponse getMemory(
            Long userId,
            Long memoryId
    ) {

        validateUserId(userId);
        validateMemoryId(memoryId);

        return memoryRepository
                .findByIdAndUserId(memoryId, userId)
                .map(UserMemoryResponse::from)
                .orElseThrow(() ->
                        notFound("长期记忆不存在")
                );
    }

    /**
     * 3. 根据业务标识查询指定记忆。
     *
     * 后续供可信业务层及候选记忆比较流程复用。
     */
    @Transactional(readOnly = true)
    public Optional<UserMemoryResponse> findByKey(
            Long userId,
            String memoryKey
    ) {

        validateUserId(userId);

        if (memoryKey == null
                || memoryKey.length() > 128
                || !memoryKey.matches(
                "^[a-z0-9]+(?:[._-][a-z0-9]+)*$"
        )) {

            throw badRequest("记忆标识不合法");
        }

        return memoryRepository
                .findByUserIdAndMemoryKey(
                        userId,
                        memoryKey
                )
                .map(UserMemoryResponse::from);
    }

    /**
     * 4. 分页查询长期记忆。
     */
    @Transactional(readOnly = true)
    public Slice<UserMemoryResponse> listMemories(
            Long userId,
            MemoryCategory category,
            MemoryStatus status,
            int page,
            int size
    ) {

        validateUserId(userId);

        if (page < 0 || size < 1 || size > 50) {

            throw badRequest("分页参数不合法");
        }

        PageRequest pageable =
                PageRequest.of(page, size);

        Slice<UserMemoryEntity> slice;

        if (category != null && status != null) {

            slice = memoryRepository
                    .findByUserIdAndCategoryAndStatusOrderByUpdatedAtDescIdDesc(
                            userId,
                            category,
                            status,
                            pageable
                    );

        } else if (category != null) {

            slice = memoryRepository
                    .findByUserIdAndCategoryOrderByUpdatedAtDescIdDesc(
                            userId,
                            category,
                            pageable
                    );

        } else if (status != null) {

            slice = memoryRepository
                    .findByUserIdAndStatusOrderByUpdatedAtDescIdDesc(
                            userId,
                            status,
                            pageable
                    );

        } else {

            slice = memoryRepository
                    .findByUserIdOrderByUpdatedAtDescIdDesc(
                            userId,
                            pageable
                    );
        }

        return slice.map(UserMemoryResponse::from);
    }

    /**
     * 5. 更新已经获得用户确认的长期记忆。
     */
    @Transactional
    public UserMemoryResponse updateConfirmed(
            Long userId,
            Long memoryId,
            UpdateUserMemoryRequest request
    ) {

        validateRequest(request);

        UserMemoryEntity memory =
                findOwnedMemoryForUpdate(
                        userId,
                        memoryId
                );

        validateVersion(memory, request.version());

        String content = request.content().strip();

        // 完全相同的记忆不重复更新，也不增加版本
        boolean unchanged =

                memory.getCategory() == request.category()

                        && Objects.equals(
                        memory.getContent(),
                        content
                )

                        && memory.getSource() == request.source()

                        && Objects.equals(
                        memory.getObservedDate(),
                        request.observedDate()
                );

        if (unchanged) {

            return UserMemoryResponse.from(memory);
        }

        memory.updateConfirmedMemory(

                request.category(),

                content,

                request.source(),

                request.observedDate(),

                nowUtc()
        );

        // 提前刷新持久化状态和版本
        memoryRepository.flush();

        return UserMemoryResponse.from(memory);
    }

    /**
     * 6. 停用长期记忆。
     */
    @Transactional
    public UserMemoryResponse deactivate(
            Long userId,
            Long memoryId,
            MemoryVersionRequest request
    ) {

        validateRequest(request);

        UserMemoryEntity memory =
                findOwnedMemoryForUpdate(
                        userId,
                        memoryId
                );

        validateVersion(memory, request.version());

        if (memory.isActive()) {

            memory.deactivate();

            memoryRepository.flush();
        }

        return UserMemoryResponse.from(memory);
    }

    /**
     * 7. 重新启用长期记忆。
     */
    @Transactional
    public UserMemoryResponse reactivate(
            Long userId,
            Long memoryId,
            MemoryVersionRequest request
    ) {

        validateRequest(request);

        UserMemoryEntity memory =
                findOwnedMemoryForUpdate(
                        userId,
                        memoryId
                );

        validateVersion(memory, request.version());

        if (!memory.isActive()) {

            memory.reactivate(nowUtc());

            memoryRepository.flush();
        }

        return UserMemoryResponse.from(memory);
    }

    /**
     * 8. 永久删除当前长期记忆记录。
     */
    @Transactional
    public void delete(
            Long userId,
            Long memoryId,
            Long version
    ) {

        UserMemoryEntity memory =
                findOwnedMemoryForUpdate(
                        userId,
                        memoryId
                );

        validateVersion(memory, version);

        memoryRepository.delete(memory);

        memoryRepository.flush();
    }

    /**
     * 9. 获取属于当前用户的记忆并加写锁。
     */
    private UserMemoryEntity findOwnedMemoryForUpdate(
            Long userId,
            Long memoryId
    ) {

        validateUserId(userId);
        validateMemoryId(memoryId);

        return memoryRepository
                .findForUpdate(
                        memoryId,
                        userId
                )
                .orElseThrow(() ->
                        notFound("长期记忆不存在")
                );
    }

    /**
     * 10. 校验客户端版本。
     */
    private void validateVersion(
            UserMemoryEntity memory,
            Long version
    ) {

        if (version == null || version < 0) {

            throw badRequest("记忆版本号不合法");
        }

        if (!Objects.equals(
                memory.getVersion(),
                version
        )) {

            throw conflict(
                    "长期记忆已经发生变化，请刷新后重试"
            );
        }
    }

    /**
     * 11. 服务层 DTO 校验。
     */
    private void validateRequest(Object request) {

        if (request == null
                || !validator.validate(request).isEmpty()) {

            throw badRequest("长期记忆请求参数不合法");
        }
    }

    /**
     * 12. 用户身份校验。
     */
    private void validateUserId(Long userId) {

        if (userId == null || userId <= 0) {

            throw new ResponseStatusException(
                    HttpStatus.UNAUTHORIZED,
                    "无效的用户身份"
            );
        }
    }

    /**
     * 13. 记忆 ID 校验。
     */
    private void validateMemoryId(Long memoryId) {

        if (memoryId == null || memoryId <= 0) {

            throw badRequest("记忆ID不合法");
        }
    }

    /**
     * 14. 识别指定的数据库唯一键冲突。
     */
    private boolean isDuplicateMemoryKey(
            Throwable exception
    ) {

        Throwable cause = exception;

        while (cause != null) {

            if (cause instanceof
                    org.hibernate.exception.ConstraintViolationException violation) {

                String name =
                        violation.getConstraintName();

                if (name != null) {

                    String normalized = name
                            .replace("`", "")
                            .replace("'", "")
                            .replace("\"", "")
                            .toLowerCase(Locale.ROOT);

                    if (normalized.equals(
                            "uk_user_memory_key"
                    ) || normalized.endsWith(
                            ".uk_user_memory_key"
                    )) {

                        return true;
                    }
                }
            }

            cause = cause.getCause();
        }

        return false;
    }

    /**
     * 15. 获取 UTC 时间。
     */
    private LocalDateTime nowUtc() {

        return LocalDateTime
                .now(ZoneOffset.UTC)
                .truncatedTo(ChronoUnit.MICROS);
    }

    // 16. 统一业务异常

    private ResponseStatusException badRequest(
            String message
    ) {

        return new ResponseStatusException(
                HttpStatus.BAD_REQUEST,
                message
        );
    }

    private ResponseStatusException notFound(
            String message
    ) {

        return new ResponseStatusException(
                HttpStatus.NOT_FOUND,
                message
        );
    }

    private ResponseStatusException conflict(
            String message
    ) {

        return new ResponseStatusException(
                HttpStatus.CONFLICT,
                message
        );
    }

    /**
     * 执行已经获得用户确认的长期记忆变更。
     *
     * targetId 和 targetVersion 均为空：
     *     新增长期记忆。
     *
     * targetId 和 targetVersion 均存在：
     *     修改指定版本的长期记忆。
     *
     * Optional.empty() 表示业务目标已经失效。
     */
    @Transactional(propagation = Propagation.MANDATORY)
    public Optional<UserMemoryResponse> applyApprovedMemory(

            Long userId,

            Long targetId,

            Long targetVersion,

            CreateUserMemoryRequest request

    ) {

        // 1. 校验请求
        validateUserId(userId);

        validateRequest(request);

        // 2. 校验业务目标参数
        if ((targetId == null)
                != (targetVersion == null)) {

            throw badRequest("记忆目标参数不完整");
        }

        if (targetId != null
                && (targetId <= 0 || targetVersion < 0)) {

            throw badRequest("记忆目标参数不合法");
        }

        // 3. 创建新的长期记忆
        if (targetId == null) {

            // 候选申请创建后，用户可能已经添加了相同记忆
            if (memoryRepository.existsByUserIdAndMemoryKey(

                    userId,

                    request.memoryKey()

            )) {

                return Optional.empty();
            }

            return Optional.of(

                    createConfirmed(
                            userId,
                            request
                    )
            );
        }

        // 4. 获取目标记忆并加锁
        UserMemoryEntity memory =
                memoryRepository.findForUpdate(

                        targetId,

                        userId

                ).orElse(null);

        // 5. 检查归属及存在性
        if (memory == null) {

            return Optional.empty();
        }

        // 6. 不允许 Agent 修改已经停用的记忆
        if (!memory.isActive()) {

            return Optional.empty();
        }

        // 7. 检查生成申请时的目标版本
        if (!Objects.equals(

                memory.getVersion(),

                targetVersion

        )) {

            return Optional.empty();
        }

        // 8. 禁止候选申请重新绑定其他业务标识
        if (!Objects.equals(

                memory.getMemoryKey(),

                request.memoryKey()

        )) {

            return Optional.empty();
        }

        // 9. 构造正式更新请求
        UpdateUserMemoryRequest updateRequest =
                new UpdateUserMemoryRequest(

                        targetVersion,

                        request.category(),

                        request.content(),

                        request.source(),

                        request.observedDate()
                );

        // 10. 复用已有记忆更新逻辑
        return Optional.of(

                updateConfirmed(

                        userId,

                        targetId,

                        updateRequest
                )
        );
    }
}