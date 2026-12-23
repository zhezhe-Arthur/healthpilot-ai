
package com.healthpilot.server.geo.exception;

import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

/**
 * 地理区域不存在或已经停用。
 */
public class GeoRegionNotFoundException
        extends ResponseStatusException {

    public GeoRegionNotFoundException(Long regionId) {

        super(
                HttpStatus.NOT_FOUND,
                "地理区域不存在或已停用，regionId=" + regionId
        );
    }
}
