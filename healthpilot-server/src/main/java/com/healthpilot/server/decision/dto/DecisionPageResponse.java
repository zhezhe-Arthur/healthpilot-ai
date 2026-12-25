package com.healthpilot.server.decision.dto;

import org.springframework.data.domain.Slice;

import java.util.List;

/**
 * 人工决策分页查询结果。
 */
public record DecisionPageResponse(

        List<DecisionResponse> decisions,

        int page,

        int size,

        boolean hasNext

) {

    public DecisionPageResponse {

        decisions = List.copyOf(decisions);
    }


    public static DecisionPageResponse from(
            Slice<DecisionResponse> slice
    ) {

        return new DecisionPageResponse(

                slice.getContent(),

                slice.getNumber(),

                slice.getSize(),

                slice.hasNext()
        );
    }
}