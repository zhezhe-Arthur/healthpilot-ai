package com.healthpilot.server.agent.controller;

import com.healthpilot.server.agent.dto.ConversationDetailResponse;
import com.healthpilot.server.agent.dto.ConversationListResponse;
import com.healthpilot.server.agent.dto.MessagePageResponse;
import com.healthpilot.server.agent.dto.UpdateConversationRequest;

import com.healthpilot.server.agent.service.ConversationService;
import com.healthpilot.server.agent.service.MessageService;

import com.healthpilot.server.auth.security.AuthenticatedUser;
import com.healthpilot.server.common.ApiResponse;

import jakarta.validation.Valid;

import org.springframework.security.core.annotation.AuthenticationPrincipal;

import org.springframework.web.bind.annotation.*;

/**
 * AI Agent 历史会话管理接口。
 *
 * 负责：
 * 1. 查询会话列表
 * 2. 查询会话详情
 * 3. 查询历史消息
 * 4. 修改会话标题
 * 5. 删除会话
 */
@RestController
@RequestMapping("/api/v1/agent/conversations")
public class AgentConversationController {

    private final ConversationService conversationService;

    private final MessageService messageService;

    public AgentConversationController(
            ConversationService conversationService,
            MessageService messageService
    ) {
        this.conversationService = conversationService;
        this.messageService = messageService;
    }

    /**
     * 分页查询当前用户的会话列表。
     */
    @GetMapping
    public ApiResponse<ConversationListResponse> listConversations(

            @AuthenticationPrincipal
            AuthenticatedUser currentUser,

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

        ConversationListResponse response =
                conversationService.listConversations(
                        currentUser.id(),
                        page,
                        size
                );

        return ApiResponse.success(response);
    }

    /**
     * 查询指定会话详情。
     */
    @GetMapping("/{threadId}")
    public ApiResponse<ConversationDetailResponse> getConversation(

            @AuthenticationPrincipal
            AuthenticatedUser currentUser,

            @PathVariable("threadId")
            String threadId
    ) {

        ConversationDetailResponse response =
                conversationService.getConversation(
                        currentUser.id(),
                        threadId
                );

        return ApiResponse.success(response);
    }

    /**
     * 使用游标分页查询历史消息。
     */
    @GetMapping("/{threadId}/messages")
    public ApiResponse<MessagePageResponse> listMessages(

            @AuthenticationPrincipal
            AuthenticatedUser currentUser,

            @PathVariable("threadId")
            String threadId,

            @RequestParam(
                    name = "beforeId",
                    required = false
            )
            String beforeId,

            @RequestParam(
                    name = "size",
                    defaultValue = "20"
            )
            int size
    ) {

        MessagePageResponse response =
                messageService.listMessages(
                        currentUser.id(),
                        threadId,
                        beforeId,
                        size
                );

        return ApiResponse.success(response);
    }

    /**
     * 修改会话标题。
     */
    @PatchMapping("/{threadId}")
    public ApiResponse<ConversationDetailResponse> renameConversation(

            @AuthenticationPrincipal
            AuthenticatedUser currentUser,

            @PathVariable("threadId")
            String threadId,

            @Valid
            @RequestBody
            UpdateConversationRequest request
    ) {

        ConversationDetailResponse response =
                conversationService.renameConversation(
                        currentUser.id(),
                        threadId,
                        request.title()
                );

        return ApiResponse.success(response);
    }

    /**
     * 逻辑删除指定会话。
     */
    @DeleteMapping("/{threadId}")
    public ApiResponse<Void> deleteConversation(

            @AuthenticationPrincipal
            AuthenticatedUser currentUser,

            @PathVariable("threadId")
            String threadId
    ) {

        conversationService.deleteConversation(
                currentUser.id(),
                threadId
        );

        return ApiResponse.success(null);
    }
}