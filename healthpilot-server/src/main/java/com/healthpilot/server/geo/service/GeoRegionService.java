
package com.healthpilot.server.geo.service;

import com.healthpilot.server.geo.dto.GeoRegionDetailResponse;
import com.healthpilot.server.geo.dto.GeoRegionPathNode;
import com.healthpilot.server.geo.dto.GeoRegionResponse;
import com.healthpilot.server.geo.entity.GeoRegionEntity;
import com.healthpilot.server.geo.enums.GeoRegionLevel;
import com.healthpilot.server.geo.exception.GeoRegionNotFoundException;
import com.healthpilot.server.geo.importer.support.GeoAliasNormalizer;
import com.healthpilot.server.geo.repository.GeoRegionAliasRepository;
import com.healthpilot.server.geo.repository.GeoRegionRepository;

import org.springframework.data.domain.PageRequest;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.util.*;

/**
 * 地理区域查询服务。
 */
@Service
@Transactional(readOnly = true)
public class GeoRegionService {

    private static final int MAX_SEARCH_LIMIT = 50;

    private static final int MAX_KEYWORD_LENGTH = 100;

    /**
     * 当前行政区域最多四层。
     */
    private static final int MAX_PATH_DEPTH = 4;

    private final GeoRegionRepository regionRepository;

    private final GeoRegionAliasRepository aliasRepository;

    public GeoRegionService(
            GeoRegionRepository regionRepository,
            GeoRegionAliasRepository aliasRepository
    ) {
        this.regionRepository = regionRepository;
        this.aliasRepository = aliasRepository;
    }

    /**
     * 查询国家及地区。
     */
    public List<GeoRegionResponse> listCountries() {

        List<GeoRegionEntity> regions =
                regionRepository
                        .findByLevelAndEnabledTrueOrderByNameAscIdAsc(
                                GeoRegionLevel.COUNTRY
                        );

        return buildRegionResponses(regions);
    }

    /**
     * 查询指定区域的直接子区域。
     */
    public List<GeoRegionResponse> listChildren(Long parentId) {

        requireEnabledRegion(parentId);

        List<GeoRegionEntity> children =
                regionRepository
                        .findByParentIdAndEnabledTrueOrderByNameAscIdAsc(
                                parentId
                        );

        return buildRegionResponses(children);
    }

    /**
     * 查询区域详情。
     */
    public GeoRegionDetailResponse getRegionDetail(Long regionId) {

        GeoRegionEntity region =
                requireEnabledRegion(regionId);

        return buildRegionDetails(List.of(region)).get(0);
    }

    /**
     * 搜索已启用的地理区域（含国家、省级等不可选区域）。
     *
     * 是否可作为最终所在地由 UserLocationService 在保存时校验，
     * 搜索只负责按 enabled 展示候选。
     *
     * 1. 关键词标准化。
     * 2. 精确匹配优先。
     * 3. 前缀匹配补充。
     * 4. 根据区域 ID 去重。
     * 5. 批量构建行政路径。
     */
    public List<GeoRegionDetailResponse> search(
            String keyword,
            int limit
    ) {

        validateSearchArguments(keyword, limit);

        String normalizedKeyword;

        try {
            normalizedKeyword = GeoAliasNormalizer.normalize(keyword);
        } catch (IllegalArgumentException exception) {
            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST,
                    "搜索关键词不合法或超出长度限制"
            );
        }

        if (normalizedKeyword.isBlank()) {
            return List.of();
        }

        Map<Long, GeoRegionEntity> matchedRegions =
                new LinkedHashMap<>();

        // 第一阶段：精确匹配。
        List<GeoRegionEntity> exactMatches =
                aliasRepository.searchExact(
                        normalizedKeyword,
                        PageRequest.of(0, limit)
                );

        appendMatches(
                matchedRegions,
                exactMatches,
                limit
        );

        // 第二阶段：前缀匹配。
        if (matchedRegions.size() < limit) {

            String pattern =
                    escapeLikeKeyword(normalizedKeyword) + "%";

            List<GeoRegionEntity> prefixMatches =
                    aliasRepository.searchPrefix(
                            pattern,
                            PageRequest.of(0, limit)
                    );

            appendMatches(
                    matchedRegions,
                    prefixMatches,
                    limit
            );
        }

        return buildRegionDetails(
                new ArrayList<>(matchedRegions.values())
        );
    }

    /**
     * 查询已启用区域，不存在时返回 404。
     */
    private GeoRegionEntity requireEnabledRegion(
            Long regionId
    ) {

        if (regionId == null || regionId <= 0) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST,
                    "地理区域 ID 必须大于 0"
            );
        }

        return regionRepository
                .findByIdAndEnabledTrue(regionId)
                .orElseThrow(
                        () -> new GeoRegionNotFoundException(regionId)
                );
    }

    /**
     * 校验搜索参数。
     */
    private void validateSearchArguments(
            String keyword,
            int limit
    ) {

        if (keyword == null || keyword.isBlank()) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST,
                    "搜索关键词不能为空"
            );
        }

        if (keyword.codePointCount(0, keyword.length())
                > MAX_KEYWORD_LENGTH) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST,
                    "搜索关键词不能超过 100 个字符"
            );
        }

        if (limit < 1 || limit > MAX_SEARCH_LIMIT) {

            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST,
                    "搜索结果数量必须在 1～50 之间"
            );
        }
    }

    /**
     * 转义 LIKE 特殊字符。
     *
     * Repository 中使用 ESCAPE '!'。
     */
    private String escapeLikeKeyword(String keyword) {

        return keyword
                .replace("!", "!!")
                .replace("%", "!%")
                .replace("_", "!_");
    }

    /**
     * 按区域 ID 去重，并保持原始排序。
     */
    private void appendMatches(
            Map<Long, GeoRegionEntity> target,
            List<GeoRegionEntity> matches,
            int limit
    ) {

        for (GeoRegionEntity region : matches) {

            if (target.size() >= limit) {
                break;
            }

            target.putIfAbsent(
                    region.getId(),
                    region
            );
        }
    }

    /**
     * 批量查询哪些区域存在有效子区域。
     */
    private Set<Long> findRegionsWithChildren(
            List<GeoRegionEntity> regions
    ) {

        if (regions.isEmpty()) {
            return Set.of();
        }

        List<Long> regionIds = regions.stream()
                .map(GeoRegionEntity::getId)
                .toList();

        return new HashSet<>(
                regionRepository
                        .findParentIdsWithEnabledChildren(regionIds)
        );
    }

    /**
     * 构建简要区域列表。
     */
    private List<GeoRegionResponse> buildRegionResponses(
            List<GeoRegionEntity> regions
    ) {

        Set<Long> regionsWithChildren =
                findRegionsWithChildren(regions);

        return regions.stream()
                .map(region -> GeoRegionResponse.from(
                        region,
                        regionsWithChildren.contains(region.getId())
                ))
                .toList();
    }

    /**
     * 批量构建详细区域响应。
     */
    private List<GeoRegionDetailResponse> buildRegionDetails(
            List<GeoRegionEntity> regions
    ) {

        if (regions.isEmpty()) {
            return List.of();
        }

        Set<Long> regionsWithChildren =
                findRegionsWithChildren(regions);

        Map<Long, GeoRegionEntity> regionMap =
                loadAncestorRegions(regions);

        return regions.stream()
                .map(region -> GeoRegionDetailResponse.from(
                        region,
                        regionsWithChildren.contains(region.getId()),
                        buildPath(region, regionMap)
                ))
                .toList();
    }

    /**
     * 按行政层级批量加载父区域。
     *
     * 避免每个搜索结果分别查询完整行政路径。
     */
    private Map<Long, GeoRegionEntity> loadAncestorRegions(
            List<GeoRegionEntity> regions
    ) {

        Map<Long, GeoRegionEntity> regionMap =
                new HashMap<>();

        Set<Long> pendingParentIds =
                new HashSet<>();

        // 将已有区域放入 Map。
        for (GeoRegionEntity region : regions) {

            regionMap.put(
                    region.getId(),
                    region
            );

            if (region.getParentId() != null) {

                pendingParentIds.add(
                        region.getParentId()
                );
            }
        }

        // 最多加载三层父区域。
        for (int depth = 1;
             depth < MAX_PATH_DEPTH;
             depth++) {

            pendingParentIds.removeAll(regionMap.keySet());

            if (pendingParentIds.isEmpty()) {
                break;
            }

            List<GeoRegionEntity> parents =
                    regionRepository.findByIdIn(
                            pendingParentIds
                    );

            Set<Long> nextParentIds =
                    new HashSet<>();

            for (GeoRegionEntity parent : parents) {

                regionMap.put(
                        parent.getId(),
                        parent
                );

                if (parent.getParentId() != null) {

                    nextParentIds.add(
                            parent.getParentId()
                    );
                }
            }

            pendingParentIds = nextParentIds;
        }

        return regionMap;
    }

    /**
     * 构建从国家到目标区域的完整行政路径。
     */
    private List<GeoRegionPathNode> buildPath(
            GeoRegionEntity region,
            Map<Long, GeoRegionEntity> regionMap
    ) {

        Deque<GeoRegionPathNode> path =
                new ArrayDeque<>();

        Set<Long> visitedIds =
                new HashSet<>();

        GeoRegionEntity current = region;

        while (current != null) {

            // 防止异常数据产生循环引用。
            if (!visitedIds.add(current.getId())) {

                throw new IllegalStateException(
                        "地理区域存在循环父子关联，regionId="
                                + region.getId()
                );
            }

            // 防止异常行政层级。
            if (path.size() >= MAX_PATH_DEPTH) {

                throw new IllegalStateException(
                        "地理区域行政层级超过限制，regionId="
                                + region.getId()
                );
            }

            if (!current.isEnabled()) {

                throw new IllegalStateException(
                        "有效区域关联了已停用父区域，regionId="
                                + region.getId()
                );
            }

            if (!Objects.equals(
                    region.getCountryCode(),
                    current.getCountryCode()
            )) {

                throw new IllegalStateException(
                        "地理区域存在跨国家父子关联，regionId="
                                + region.getId()
                );
            }

            // 从队列头部插入，最终形成正向行政路径。
            path.addFirst(
                    GeoRegionPathNode.from(current)
            );

            Long parentId = current.getParentId();

            if (parentId == null) {

                if (current.getLevel()
                        != GeoRegionLevel.COUNTRY) {

                    throw new IllegalStateException(
                            "行政路径未到达国家级区域，regionId="
                                    + region.getId()
                    );
                }

                break;
            }

            current = regionMap.get(parentId);

            if (current == null) {

                throw new IllegalStateException(
                        "地理区域父节点不存在，parentId="
                                + parentId
                );
            }
        }

        return List.copyOf(path);
    }
}
