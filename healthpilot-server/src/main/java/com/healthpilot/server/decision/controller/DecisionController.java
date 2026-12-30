package com.healthpilot.server.decision.controller;

import com.healthpilot.server.auth.security.AuthenticatedUser;
import com.healthpilot.server.agent.dto.MessageResponse;
import com.healthpilot.server.agent.service.AgentResumeService;
import com.healthpilot.server.common.ApiResponse;

import com.healthpilot.server.decision.dto.DecisionPageResponse;
import com.healthpilot.server.decision.dto.DecisionResponse;
import com.healthpilot.server.decision.dto.ResolveDecisionRequest;

import com.healthpilot.server.decision.enums.DecisionStatus;
import com.healthpilot.server.decision.enums.DecisionType;
import com.healthpilot.server.decision.service.DecisionService;

import jakarta.validation.Valid;

import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;

import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * 人工参与决策 REST 接口。
 */
@RestController
@RequestMapping("/api/v1/decisions")
public class DecisionController {

    private final DecisionService decisionService;
    private final AgentResumeService resumeService;
    private static final Logger logger = LoggerFactory.getLogger(DecisionController.class);


    public DecisionController(
            DecisionService decisionService,
            AgentResumeService resumeService
    ) {

        this.decisionService = decisionService;
        this.resumeService = resumeService;
    }


    /**
     * 分页查询当前用户的人工决策。
     */
    @GetMapping
    public ResponseEntity<ApiResponse<DecisionPageResponse>> list(

            @AuthenticationPrincipal
            AuthenticatedUser currentUser,

            @RequestParam(
                    name = "status",
                    required = false
            )
            DecisionStatus status,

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

        DecisionPageResponse response =
                DecisionPageResponse.from(
                        decisionService.listDecisions(
                                currentUser.id(),
                                status,
                                page,
                                size
                        )
                );

        return success(response);
    }


    /**
     * 查询决策详情。
     */
    @GetMapping("/{decisionId}")
    public ResponseEntity<ApiResponse<DecisionResponse>> get(

            @AuthenticationPrincipal
            AuthenticatedUser currentUser,

            @PathVariable("decisionId")
            Long decisionId
    ) {

        return success(
                decisionService.getDecision(
                        currentUser.id(),
                        decisionId
                )
        );
    }


    /**
     * 用户确认并执行业务决策。
     */
    @PostMapping("/{decisionId}/approve")
    public ResponseEntity<ApiResponse<DecisionResponse>> approve(

            @AuthenticationPrincipal
            AuthenticatedUser currentUser,

            @PathVariable("decisionId")
            Long decisionId,

            @Valid
            @RequestBody
            ResolveDecisionRequest request
    ) {

        var decision = decisionService.approveDecision(currentUser.id(), decisionId, request);
        resumeAfterResolution(currentUser, decisionId, decision);
        return success(decision);
    }


    /**
     * 用户拒绝业务决策。
     */
    @PostMapping("/{decisionId}/reject")
    public ResponseEntity<ApiResponse<DecisionResponse>> reject(

            @AuthenticationPrincipal
            AuthenticatedUser currentUser,

            @PathVariable("decisionId")
            Long decisionId,

            @Valid
            @RequestBody
            ResolveDecisionRequest request
    ) {

        var decision = decisionService.rejectDecision(currentUser.id(), decisionId, request);
        resumeAfterResolution(currentUser, decisionId, decision);
        return success(decision);
    }

    @PostMapping("/{decisionId}/resume")
    public ResponseEntity<ApiResponse<MessageResponse>> resume(
            @AuthenticationPrincipal AuthenticatedUser currentUser,
            @PathVariable("decisionId") Long decisionId
    ) {
        return success(resumeService.resumeIfPending(
                currentUser.id(), currentUser.sessionId(), decisionId).orElse(null));
    }

    private void resumeAfterResolution(AuthenticatedUser user, Long decisionId, DecisionResponse decision) {
        if (decision.decisionType() == DecisionType.MEMORY_CHANGE) {
            try {
                resumeService.resumeIfPending(user.id(), user.sessionId(), decisionId);
            } catch (RuntimeException exception) {
                logger.warn("Agent 暂未恢复，审批结果已保存：{}", exception.getClass().getSimpleName());
            }
        }
    }


    /**
     * 统一成功响应，并禁止缓存敏感健康数据。
     */
    private <T>
    ResponseEntity<ApiResponse<T>> success(T data) {

        return ResponseEntity
                .ok()
                .cacheControl(CacheControl.noStore())
                .body(ApiResponse.success(data));
    }
}
