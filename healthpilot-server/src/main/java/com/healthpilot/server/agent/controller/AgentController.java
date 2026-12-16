
package com.healthpilot.server.agent.controller;

import com.healthpilot.server.agent.dto.ChatRequest;
import com.healthpilot.server.agent.dto.ChatResponse;
import com.healthpilot.server.agent.service.AgentService;

import com.healthpilot.server.auth.security.AuthenticatedUser;
import com.healthpilot.server.common.ApiResponse;

import jakarta.validation.Valid;

import org.springframework.security.core.annotation.AuthenticationPrincipal;

import org.springframework.web.bind.annotation.*;

/**
 * AI Agent对话接口。
 */
@RestController
@RequestMapping("/api/v1/agent")
public class AgentController {

    private final AgentService agentService;

    public AgentController(
            AgentService agentService
    ) {

        this.agentService = agentService;
    }

    /**
     * 当前登录用户发起AI对话。
     */
    @PostMapping("/chat")
    public ApiResponse<ChatResponse> chat(

            // 从Spring Security中获取可信用户
            @AuthenticationPrincipal
            AuthenticatedUser currentUser,

            // 校验前端提交的业务参数
            @Valid
            @RequestBody
            ChatRequest request

    ) {

        ChatResponse response =
                agentService.chat(

                        // 用户和登录会话均来自可信认证上下文
                        currentUser.id(),
                        currentUser.sessionId(),

                        request
                );

        return ApiResponse.success(
                response
        );
    }
}
