package com.healthpilot.server.memory.controller;

import com.healthpilot.server.auth.security.service
        .InternalServiceAuthenticator.InternalAuthenticationContext;

import com.healthpilot.server.common.ApiResponse;

import com.healthpilot.server.memory.dto.InternalUserMemoryResponse;
import com.healthpilot.server.memory.dto.InternalUserMemoryPageResponse;

import com.healthpilot.server.memory.enums.MemoryCategory;
import com.healthpilot.server.memory.enums.MemoryStatus;

import com.healthpilot.server.memory.service.MemoryService;

import org.springframework.http.CacheControl;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;

import org.springframework.security.core.annotation.AuthenticationPrincipal;

import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

/**
 * Python Agent 长期记忆内部查询接口。
 */
@RestController
@RequestMapping("/internal/api/v1/memories")
public class InternalUserMemoryController {

    // 限制单次返回的记忆数量，控制 Agent 上下文大小
    private static final int MAX_PAGE_SIZE = 8;

    private final MemoryService memoryService;

    public InternalUserMemoryController(
            MemoryService memoryService
    ) {

        this.memoryService = memoryService;
    }

    /**
     * 1. 分页查询当前委托用户的有效长期记忆。
     */
    @GetMapping
    public ResponseEntity<ApiResponse<InternalUserMemoryPageResponse>>
    list(

            @AuthenticationPrincipal
            InternalAuthenticationContext context,

            @RequestParam(
                    name = "category",
                    required = false
            )
            MemoryCategory category,

            @RequestParam(
                    name = "page",
                    defaultValue = "0"
            )
            int page,

            @RequestParam(
                    name = "size",
                    defaultValue = "8"
            )
            int size

    ) {

        // 1.1 限制内部接口分页范围
        if (page < 0 || page > 1000
                || size < 1 || size > MAX_PAGE_SIZE) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST,
                    "记忆查询分页参数不合法"
            );
        }

        // 1.2 从已验签的认证上下文获取用户身份
        Long userId = context.userId();

        // 1.3 只读取有效记忆
        InternalUserMemoryPageResponse response =
                InternalUserMemoryPageResponse.from(

                        memoryService.listMemories(

                                userId,

                                category,

                                MemoryStatus.ACTIVE,

                                page,

                                size
                        )
                );

        return success(response);
    }

    /**
     * 2. 根据记忆业务标识精确查询有效记忆。
     */
    @GetMapping("/by-key")
    public ResponseEntity<ApiResponse<InternalUserMemoryResponse>>
    getByKey(

            @AuthenticationPrincipal
            InternalAuthenticationContext context,

            @RequestParam("memoryKey")
            String memoryKey

    ) {

        InternalUserMemoryResponse response =
                memoryService.findByKey(

                                context.userId(),

                                memoryKey
                        )
                        .filter(memory ->
                                memory.status() == MemoryStatus.ACTIVE
                        )
                        .map(InternalUserMemoryResponse::from)
                        .orElseThrow(() ->

                                new ResponseStatusException(

                                        HttpStatus.NOT_FOUND,

                                        "有效长期记忆不存在"
                                )
                        );

        return success(response);
    }

    /**
     * 3. 统一响应，禁止缓存敏感信息。
     */
    private <T> ResponseEntity<ApiResponse<T>>
    success(T data) {

        return ResponseEntity
                .ok()
                .cacheControl(CacheControl.noStore())
                .body(ApiResponse.success(data));
    }
}