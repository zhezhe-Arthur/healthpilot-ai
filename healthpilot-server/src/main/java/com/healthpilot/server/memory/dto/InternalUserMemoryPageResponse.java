package com.healthpilot.server.memory.dto;

import org.springframework.data.domain.Slice;

import java.util.List;

/**
 * 面向 Python Agent 的长期记忆分页响应。
 */
public record InternalUserMemoryPageResponse(

        List<InternalUserMemoryResponse> memories,

        int page,

        int size,

        boolean hasNext

) {

    public InternalUserMemoryPageResponse {

        memories = List.copyOf(memories);
    }

    public static InternalUserMemoryPageResponse from(
            Slice<UserMemoryResponse> slice
    ) {

        List<InternalUserMemoryResponse> memories =
                slice.getContent()
                        .stream()
                        .map(InternalUserMemoryResponse::from)
                        .toList();

        return new InternalUserMemoryPageResponse(

                memories,

                slice.getNumber(),

                slice.getSize(),

                slice.hasNext()
        );
    }
}