package com.healthpilot.server.memory.controller;

import com.healthpilot.server.auth.security.AuthenticatedUser;
import com.healthpilot.server.common.ApiResponse;

import com.healthpilot.server.memory.dto.*;
import com.healthpilot.server.memory.enums.MemoryCategory;
import com.healthpilot.server.memory.enums.MemorySource;
import com.healthpilot.server.memory.enums.MemoryStatus;

import com.healthpilot.server.memory.service.MemoryService;

import jakarta.validation.Valid;

import org.springframework.http.CacheControl;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;

import org.springframework.security.core.annotation.AuthenticationPrincipal;

import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

/**
 * 当前用户的长期记忆管理接口。
 */
@RestController
@RequestMapping("/api/v1/memories")
public class UserMemoryController {

    private final MemoryService memoryService;

    public UserMemoryController(
            MemoryService memoryService
    ) {

        this.memoryService = memoryService;
    }

    /**
     * 1. 用户主动创建长期记忆。
     */
    @PostMapping
    public ResponseEntity<ApiResponse<UserMemoryResponse>>
    create(

            @AuthenticationPrincipal
            AuthenticatedUser currentUser,

            @Valid
            @RequestBody
            CreateUserMemoryRequest request

    ) {

        requireManualSource(request.source());

        UserMemoryResponse response =
                memoryService.createConfirmed(

                        currentUser.id(),

                        request
                );

        return ResponseEntity
                .status(HttpStatus.CREATED)
                .cacheControl(CacheControl.noStore())
                .body(ApiResponse.success(response));
    }

    /**
     * 2. 分页查询当前用户长期记忆。
     */
    @GetMapping
    public ResponseEntity<ApiResponse<UserMemoryPageResponse>>
    list(

            @AuthenticationPrincipal
            AuthenticatedUser currentUser,

            @RequestParam(
                    name = "category",
                    required = false
            )
            MemoryCategory category,

            @RequestParam(
                    name = "status",
                    required = false
            )
            MemoryStatus status,

            @RequestParam(
                    name = "page",
                    defaultValue = "0"
            )
            int page,

            @RequestParam(
                    name = "size",
                    defaultValue = "20"
            )
            int size

    ) {

        UserMemoryPageResponse response =
                UserMemoryPageResponse.from(

                        memoryService.listMemories(

                                currentUser.id(),

                                category,

                                status,

                                page,

                                size
                        )
                );

        return success(response);
    }

    /**
     * 3. 获取指定长期记忆。
     */
    @GetMapping("/{memoryId}")
    public ResponseEntity<ApiResponse<UserMemoryResponse>>
    get(

            @AuthenticationPrincipal
            AuthenticatedUser currentUser,

            @PathVariable("memoryId")
            Long memoryId

    ) {

        return success(

                memoryService.getMemory(

                        currentUser.id(),

                        memoryId
                )
        );
    }

    /**
     * 4. 用户主动修改长期记忆。
     */
    @PutMapping("/{memoryId}")
    public ResponseEntity<ApiResponse<UserMemoryResponse>>
    update(

            @AuthenticationPrincipal
            AuthenticatedUser currentUser,

            @PathVariable("memoryId")
            Long memoryId,

            @Valid
            @RequestBody
            UpdateUserMemoryRequest request

    ) {

        requireManualSource(request.source());

        return success(

                memoryService.updateConfirmed(

                        currentUser.id(),

                        memoryId,

                        request
                )
        );
    }

    /**
     * 5. 停用长期记忆。
     */
    @PostMapping("/{memoryId}/deactivate")
    public ResponseEntity<ApiResponse<UserMemoryResponse>>
    deactivate(

            @AuthenticationPrincipal
            AuthenticatedUser currentUser,

            @PathVariable("memoryId")
            Long memoryId,

            @Valid
            @RequestBody
            MemoryVersionRequest request

    ) {

        return success(

                memoryService.deactivate(

                        currentUser.id(),

                        memoryId,

                        request
                )
        );
    }

    /**
     * 6. 重新启用长期记忆。
     */
    @PostMapping("/{memoryId}/reactivate")
    public ResponseEntity<ApiResponse<UserMemoryResponse>>
    reactivate(

            @AuthenticationPrincipal
            AuthenticatedUser currentUser,

            @PathVariable("memoryId")
            Long memoryId,

            @Valid
            @RequestBody
            MemoryVersionRequest request

    ) {

        return success(

                memoryService.reactivate(

                        currentUser.id(),

                        memoryId,

                        request
                )
        );
    }

    /**
     * 7. 永久删除长期记忆记录。
     */
    @DeleteMapping("/{memoryId}")
    public ResponseEntity<ApiResponse<Void>>
    delete(

            @AuthenticationPrincipal
            AuthenticatedUser currentUser,

            @PathVariable("memoryId")
            Long memoryId,

            @RequestParam("version")
            Long version

    ) {

        memoryService.delete(

                currentUser.id(),

                memoryId,

                version
        );

        return success(null);
    }

    /**
     * 8. 普通用户直接录入的信息只能标记为用户自述。
     */
    private void requireManualSource(
            MemorySource source
    ) {

        if (source != MemorySource.USER_STATEMENT) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST,
                    "手动录入记忆的信息来源必须为用户自述"
            );
        }
    }

    /**
     * 9. 统一成功响应，禁止缓存敏感记忆数据。
     */
    private <T> ResponseEntity<ApiResponse<T>>
    success(T data) {

        return ResponseEntity
                .ok()
                .cacheControl(CacheControl.noStore())
                .body(ApiResponse.success(data));
    }
}