package com.healthpilot.server.healthgoal.controller;

import com.healthpilot.server.auth.security.service.InternalServiceAuthenticator.InternalAuthenticationContext;
import com.healthpilot.server.common.ApiResponse;
import com.healthpilot.server.healthgoal.dto.HealthGoalResponse;
import com.healthpilot.server.healthgoal.entity.HealthGoalEntity.GoalStatus;
import com.healthpilot.server.healthgoal.service.HealthGoalService;
import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

@RestController
public class InternalHealthGoalController {
    private final HealthGoalService goals;

    public InternalHealthGoalController(HealthGoalService goals) {
        this.goals = goals;
    }

    @GetMapping("/internal/api/v1/health-goals")
    public ResponseEntity<ApiResponse<List<HealthGoalResponse>>> getActiveGoals(
            @AuthenticationPrincipal InternalAuthenticationContext context) {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore())
                .body(ApiResponse.success(goals.getMyGoals(context.userId(), GoalStatus.ACTIVE)));
    }
}
