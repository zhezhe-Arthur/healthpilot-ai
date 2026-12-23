package com.healthpilot.server.geo.importer;

import com.healthpilot.server.geo.importer.dto.GeoDataset;
import com.healthpilot.server.geo.importer.dto.GeoDatasetMetadata;
import com.healthpilot.server.geo.importer.dto.GeoRegionImportRow;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.DeserializationFeature;
import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.PropertyNamingStrategies;
import tools.jackson.databind.json.JsonMapper;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.util.Set;

public class GeoDatasetLoader {

    private static final Logger log =
            LoggerFactory.getLogger(GeoDatasetLoader.class);

    /**
     * 当前支持的地理数据结构版本。
     */
    private static final String SUPPORTED_SCHEMA_VERSION =
            "1.0.0";

    /**
     * 按照父级优先顺序读取数据。
     */
    private static final List<String> DATA_FILES = List.of(
            "countries.json",
            "provinces.json",
            "cities.json",
            "districts.json"
    );

    private static final Map<String, String> FILE_LEVELS =
            Map.of(
                    "countries.json", "COUNTRY",
                    "provinces.json", "PROVINCE",
                    "cities.json", "CITY",
                    "districts.json", "DISTRICT"
            );

    /**
     * 合法的父级层级。
     */
    private static final Map<String, Set<String>>
            ALLOWED_PARENT_LEVELS = Map.of(

            "PROVINCE", Set.of("COUNTRY"),

            "CITY", Set.of(
                    "COUNTRY",
                    "PROVINCE"
            ),

            "DISTRICT", Set.of(
                    "PROVINCE",
                    "CITY"
            )
    );

    /**
     * 系统支持的 IANA 时区。
     */
    private static final Set<String> AVAILABLE_TIMEZONES =
            ZoneId.getAvailableZoneIds();

    private final ObjectMapper objectMapper;

    public GeoDatasetLoader() {

        // 创建地理数据导入专用 ObjectMapper，
        // 避免影响整个项目的 JSON 配置。
        this.objectMapper = JsonMapper.builder()

                .propertyNamingStrategy(
                        PropertyNamingStrategies.SNAKE_CASE
                )

                .enable(
                        DeserializationFeature
                                .FAIL_ON_UNKNOWN_PROPERTIES
                )

                .build();
    }

    /**
     * 加载完整地理数据集。
     */
    public GeoDataset load(Path directory)
            throws IOException {

        Path dataDirectory = directory
                .toAbsolutePath()
                .normalize();

        if (!Files.isDirectory(dataDirectory)) {

            throw new IllegalArgumentException(
                    "地理数据目录不存在：" + dataDirectory
            );
        }

        log.info(
                "开始加载地理基础数据：{}",
                dataDirectory
        );

        // 第一阶段：读取元数据
        GeoDatasetMetadata metadata =
                loadMetadata(dataDirectory);

        validateMetadata(metadata);

        List<GeoRegionImportRow> regions =
                new ArrayList<>();

        // 第二阶段：依次读取四个数据文件
        for (String fileName : DATA_FILES) {

            Path file = dataDirectory.resolve(fileName);

            byte[] content = Files.readAllBytes(file);

            // 验证文件大小及 SHA-256
            verifyFile(
                    fileName,
                    content,
                    metadata
            );

            List<GeoRegionImportRow> rows =
                    objectMapper.readValue(
                            content,
                            new TypeReference<
                                    List<GeoRegionImportRow>
                                    >() {}
                    );

            if (rows == null || rows.isEmpty()) {

                throw new IllegalArgumentException(
                        "地理数据文件为空：" + fileName
                );
            }

            // 检查文件中的区域层级
            for (GeoRegionImportRow row : rows) {

                if (row == null
                        || !FILE_LEVELS.get(fileName)
                        .equals(row.level())) {

                    throw new IllegalArgumentException(
                            "文件区域层级错误：" + fileName
                    );
                }
            }

            regions.addAll(rows);

            log.info(
                    "地理数据文件加载完成：{}，记录数：{}",
                    fileName,
                    rows.size()
            );
        }

        // 第三阶段：基础数据及关联结构校验
        validateRegions(regions);

        long selectableCount = regions.stream()

                .filter(row ->
                        Boolean.TRUE.equals(row.selectable())
                )

                .count();

        log.info(
                "地理数据加载完成，版本：{}，总记录数：{}，可选择区域：{}",
                metadata.datasetVersion(),
                regions.size(),
                selectableCount
        );

        return new GeoDataset(
                metadata,
                regions
        );
    }

    /**
     * 读取 metadata.json。
     */
    private GeoDatasetMetadata loadMetadata(
            Path directory
    ) throws IOException {

        Path metadataPath =
                directory.resolve("metadata.json");

        return objectMapper.readValue(

                Files.readAllBytes(metadataPath),

                GeoDatasetMetadata.class
        );
    }

    /**
     * 验证数据版本及文件声明。
     */
    private void validateMetadata(
            GeoDatasetMetadata metadata
    ) {

        if (metadata == null) {

            throw new IllegalArgumentException(
                    "地理数据元信息为空"
            );
        }

        requireText(
                metadata.datasetVersion(),
                64,
                "datasetVersion"
        );

        if (!SUPPORTED_SCHEMA_VERSION.equals(
                metadata.schemaVersion()
        )) {

            throw new IllegalArgumentException(
                    "不支持的地理数据结构版本："
                            + metadata.schemaVersion()
            );
        }

        if (!"WGS84 (EPSG:4326)".equals(
                metadata.coordinateSystem()
        )) {

            throw new IllegalArgumentException(
                    "不支持的地理坐标系："
                            + metadata.coordinateSystem()
            );
        }

        if (metadata.dataFiles() == null) {

            throw new IllegalArgumentException(
                    "地理数据文件清单为空"
            );
        }

        for (String fileName : DATA_FILES) {

            GeoDatasetMetadata.DataFileMetadata file =
                    metadata.dataFiles().get(fileName);

            if (file == null
                    || file.bytes() == null
                    || file.bytes() <= 0
                    || file.sha256() == null
                    || !file.sha256()
                    .matches("[0-9a-fA-F]{64}")) {

                throw new IllegalArgumentException(
                        "地理数据文件元信息无效："
                                + fileName
                );
            }
        }
    }

    /**
     * 校验文件完整性。
     */
    private void verifyFile(

            String fileName,

            byte[] content,

            GeoDatasetMetadata metadata

    ) {

        GeoDatasetMetadata.DataFileMetadata expected =
                metadata.dataFiles().get(fileName);

        if (content.length != expected.bytes()) {

            throw new IllegalArgumentException(
                    "地理数据文件大小校验失败："
                            + fileName
            );
        }

        String actualHash = sha256(content);

        if (!actualHash.equalsIgnoreCase(
                expected.sha256()
        )) {

            throw new IllegalArgumentException(
                    "地理数据文件 SHA-256 校验失败："
                            + fileName
            );
        }
    }

    /**
     * 计算 SHA-256 摘要。
     */
    private String sha256(byte[] content) {

        try {

            MessageDigest digest =
                    MessageDigest.getInstance("SHA-256");

            byte[] hash = digest.digest(content);

            return HexFormat.of().formatHex(hash);

        } catch (NoSuchAlgorithmException exception) {

            throw new IllegalStateException(
                    "当前 Java 环境不支持 SHA-256",
                    exception
            );
        }
    }

    /**
     * 校验区域唯一性及父子关系。
     */
    private void validateRegions(
            List<GeoRegionImportRow> regions
    ) {

        Map<String, GeoRegionImportRow> regionMap =
                new HashMap<>();

        // 第一轮：验证记录并建立全局索引
        for (GeoRegionImportRow row : regions) {

            validateRegion(row);

            GeoRegionImportRow previous =
                    regionMap.putIfAbsent(
                            row.regionKey(),
                            row
                    );

            if (previous != null) {

                throw new IllegalArgumentException(
                        "地理区域编码重复："
                                + row.regionKey()
                );
            }
        }

        // 第二轮：验证父子关系
        for (GeoRegionImportRow row : regions) {

            if ("COUNTRY".equals(row.level())) {

                if (row.parentKey() != null) {

                    throw new IllegalArgumentException(
                            "国家及地区不能存在父级："
                                    + row.regionKey()
                    );
                }

                continue;
            }

            if (row.parentKey() == null) {

                throw new IllegalArgumentException(
                        "区域缺少父级："
                                + row.regionKey()
                );
            }

            GeoRegionImportRow parent =
                    regionMap.get(row.parentKey());

            if (parent == null) {

                throw new IllegalArgumentException(
                        "父级区域不存在："
                                + row.regionKey()
                );
            }

            Set<String> allowedLevels =
                    ALLOWED_PARENT_LEVELS.get(row.level());

            if (allowedLevels == null
                    || !allowedLevels.contains(
                    parent.level()
            )) {

                throw new IllegalArgumentException(
                        "父级区域层级错误："
                                + row.regionKey()
                );
            }

            if (!row.countryCode().equals(
                    parent.countryCode()
            )) {

                throw new IllegalArgumentException(
                        "父子区域国家编码不一致："
                                + row.regionKey()
                );
            }

            if (Boolean.TRUE.equals(row.enabled())
                    && !Boolean.TRUE.equals(parent.enabled())) {

                throw new IllegalArgumentException(
                        "启用区域关联了停用父级："
                                + row.regionKey()
                );
            }
        }
    }

    /**
     * 校验单条地理区域记录。
     */
    private void validateRegion(
            GeoRegionImportRow row
    ) {

        requireText(
                row.regionKey(),
                128,
                "regionKey"
        );

        requireText(
                row.name(),
                512,
                "name"
        );

        requireText(
                row.source(),
                32,
                "source"
        );

        if (row.countryCode() == null
                || !row.countryCode().matches("[A-Z]{2}")) {

            throw new IllegalArgumentException(
                    "国家或地区编码无效："
                            + row.regionKey()
            );
        }

        validateLength(row.parentKey(), 128, "parentKey");
        validateLength(row.admin1Code(), 64, "admin1Code");
        validateLength(row.admin2Code(), 64, "admin2Code");
        validateLength(row.admin3Code(), 64, "admin3Code");

        validateLength(
                row.administrativeCode(),
                64,
                "administrativeCode"
        );

        validateLength(
                row.administrativeType(),
                64,
                "administrativeType"
        );

        validateLength(row.sourceId(), 128, "sourceId");
        validateLength(row.nameZh(), 512, "nameZh");
        validateLength(row.nameEn(), 512, "nameEn");
        validateLength(row.timezone(), 128, "timezone");
        validateLength(row.featureCode(), 32, "featureCode");

        if (row.enabled() == null
                || row.selectable() == null) {

            throw new IllegalArgumentException(
                    "区域状态字段缺失："
                            + row.regionKey()
            );
        }

        if (row.population() != null
                && row.population() < 0) {

            throw new IllegalArgumentException(
                    "人口数据无效："
                            + row.regionKey()
            );
        }

        validateCoordinates(row);

        // 有时区的记录必须使用有效 IANA 时区
        if (row.timezone() != null
                && !AVAILABLE_TIMEZONES.contains(
                row.timezone()
        )) {

            throw new IllegalArgumentException(
                    "无效 IANA 时区："
                            + row.regionKey()
                            + " / "
                            + row.timezone()
            );
        }

        // 验证可选择区域
        if (Boolean.TRUE.equals(row.selectable())) {

            boolean validLevel =
                    "CITY".equals(row.level())
                            || "DISTRICT".equals(row.level());

            if (!validLevel
                    || !Boolean.TRUE.equals(row.enabled())
                    || row.latitude() == null
                    || row.longitude() == null
                    || row.timezone() == null) {

                throw new IllegalArgumentException(
                        "可选择区域不符合条件："
                                + row.regionKey()
                );
            }
        }

        // 验证搜索别名
        if (row.aliases() == null) {

            throw new IllegalArgumentException(
                    "区域缺少别名数组："
                            + row.regionKey()
            );
        }

        for (String alias : row.aliases()) {

            requireText(
                    alias,
                    512,
                    "alias"
            );
        }
    }

    /**
     * 验证经纬度。
     */
    private void validateCoordinates(
            GeoRegionImportRow row
    ) {

        Double latitude = row.latitude();
        Double longitude = row.longitude();

        // 经纬度允许同时为空
        if (latitude == null && longitude == null) {
            return;
        }

        if (latitude == null
                || longitude == null
                || !Double.isFinite(latitude)
                || !Double.isFinite(longitude)
                || latitude < -90
                || latitude > 90
                || longitude < -180
                || longitude > 180) {

            throw new IllegalArgumentException(
                    "区域经纬度不合法："
                            + row.regionKey()
            );
        }
    }

    private void requireText(

            String value,

            int maxLength,

            String field

    ) {

        if (value == null || value.isBlank()) {

            throw new IllegalArgumentException(
                    "必填字段不能为空：" + field
            );
        }

        validateLength(
                value,
                maxLength,
                field
        );
    }

    private void validateLength(

            String value,

            int maxLength,

            String field

    ) {

        if (value != null
                && value.codePointCount(
                0,
                value.length()
        ) > maxLength) {

            throw new IllegalArgumentException(
                    "字段长度超出数据库限制：" + field
            );
        }
    }
}
