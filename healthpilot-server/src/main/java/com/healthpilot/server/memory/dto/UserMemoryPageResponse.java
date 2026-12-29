package com.healthpilot.server.memory.dto;

import org.springframework.data.domain.Slice;

import java.util.List;

/**
 * 长期记忆分页响应。
 */
public record UserMemoryPageResponse(

        List<UserMemoryResponse> memories,

        int page,

        int size,

        boolean hasNext

) {

    public UserMemoryPageResponse {

        memories = List.copyOf(memories);
    }

    public static UserMemoryPageResponse from(
            Slice<UserMemoryResponse> slice
    ) {

        return new UserMemoryPageResponse(

                slice.getContent(),

                slice.getNumber(),

                slice.getSize(),

                slice.hasNext()
        );
    }
}