
package com.healthpilot.server.geo.controller;

import com.healthpilot.server.geo.dto.GeoRegionDetailResponse;
import com.healthpilot.server.geo.dto.GeoRegionResponse;
import com.healthpilot.server.geo.service.GeoRegionService;

import org.springframework.web.bind.annotation.*;

import com.healthpilot.server.common.ApiResponse;

import java.util.List;

/**
 * 地理区域查询接口。
 */
@RestController
@RequestMapping("/api/v1/geo")
public class GeoRegionController {

    private final GeoRegionService geoRegionService;

    public GeoRegionController(
            GeoRegionService geoRegionService
    ) {

        this.geoRegionService = geoRegionService;
    }


    @GetMapping("/countries")
    public ApiResponse<List<GeoRegionResponse>> listCountries() {

        return ApiResponse.success(
                geoRegionService.listCountries()
        );
    }

    @GetMapping("/regions/{id}/children")
    public ApiResponse<List<GeoRegionResponse>> listChildren(
            @PathVariable("id") Long id
    ) {

        return ApiResponse.success(
                geoRegionService.listChildren(id)
        );
    }

    @GetMapping("/regions/search")
    public ApiResponse<List<GeoRegionDetailResponse>> search(
            @RequestParam("keyword") String keyword,
            @RequestParam(
                    name = "limit",
                    defaultValue = "20"
            ) int limit
    ) {

        return ApiResponse.success(
                geoRegionService.search(keyword, limit)
        );
    }

    @GetMapping("/regions/{id}")
    public ApiResponse<GeoRegionDetailResponse> getRegionDetail(
            @PathVariable("id") Long id
    ) {

        return ApiResponse.success(
                geoRegionService.getRegionDetail(id)
        );
    }

}
