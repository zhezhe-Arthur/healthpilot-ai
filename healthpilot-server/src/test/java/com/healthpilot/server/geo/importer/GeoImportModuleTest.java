
package com.healthpilot.server.geo.importer;

import com.healthpilot.geoimport.GeoImportApplication;
import com.healthpilot.server.geo.importer.dto.GeoDataset;
import com.healthpilot.server.geo.importer.dto.GeoDatasetMetadata;
import com.healthpilot.server.geo.importer.dto.GeoRegionImportResult;
import com.healthpilot.server.geo.importer.dto.GeoRegionImportRow;
import com.healthpilot.server.geo.importer.repository.GeoImportRepository;
import com.healthpilot.server.geo.importer.service.GeoImportService;

import org.flywaydb.core.Flyway;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Import;
import org.springframework.core.env.MapPropertySource;
import org.springframework.core.env.StandardEnvironment;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;
import org.springframework.jdbc.datasource.DriverManagerDataSource;
import org.springframework.test.context.junit.jupiter.SpringJUnitConfig;
import org.springframework.transaction.annotation.EnableTransactionManagement;
import org.springframework.transaction.support.TransactionTemplate;

import javax.sql.DataSource;

import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.*;

@SpringJUnitConfig(GeoImportModuleTest.TestConfig.class)
class GeoImportModuleTest {

    private static final String TEST_DATABASE =
            "healthpilot_geo_test_db";

    private static final String VERSION_1 =
            "2026.12.23-1";

    private static final String VERSION_2 =
            "2026.12.23-2";

    private static final String COUNTRY_KEY =
            "COUNTRY:CN";

    private static final String PROVINCE_KEY =
            "PROVINCE:CN:440000";

    private static final String CITY_KEY =
            "CITY:CN:440300";

    private static final String DISTRICT_KEY =
            "DISTRICT:CN:440307";

    @Autowired
    private GeoImportService importService;

    @Autowired
    private JdbcTemplate jdbcTemplate;

    @Autowired
    private DataSourceTransactionManager transactionManager;

    @Configuration
    @EnableTransactionManagement
    @Import({
            GeoImportRepository.class,
            GeoImportService.class
    })
    static class TestConfig {

        @Bean
        DataSource dataSource() {

            DriverManagerDataSource dataSource =
                    new DriverManagerDataSource();

            dataSource.setDriverClassName(
                    "com.mysql.cj.jdbc.Driver"
            );

            dataSource.setUrl(
                    "jdbc:mysql://127.0.0.1:3306/"
                            + TEST_DATABASE
                            + "?serverTimezone=UTC"
                            + "&characterEncoding=UTF-8"
            );

            dataSource.setUsername(
                    Objects.requireNonNull(
                            System.getenv("HP_GEO_TEST_DB_USER"),
                            "缺少测试数据库用户名"
                    )
            );

            dataSource.setPassword(
                    Objects.requireNonNull(
                            System.getenv("HP_GEO_TEST_DB_PASSWORD"),
                            "缺少测试数据库密码"
                    )
            );

            return dataSource;
        }

        @Bean(initMethod = "migrate")
        Flyway flyway(DataSource dataSource) {

            return Flyway.configure()
                    .dataSource(dataSource)
                    .locations("classpath:db/migration")
                    .cleanDisabled(true)
                    .load();
        }

        @Bean
        JdbcTemplate jdbcTemplate(
                DataSource dataSource,
                Flyway flyway
        ) {

            return new JdbcTemplate(dataSource);
        }

        @Bean
        DataSourceTransactionManager transactionManager(
                DataSource dataSource
        ) {

            return new DataSourceTransactionManager(
                    dataSource
            );
        }
    }

    /**
     * 每次测试之前清理专用测试库的地理数据。
     *
     * 严禁连接开发数据库执行此操作。
     */
    @BeforeEach
    void resetDatabase() {

        String actualDatabase =
                jdbcTemplate.queryForObject(
                        "SELECT DATABASE()",
                        String.class
                );

        assertEquals(
                TEST_DATABASE,
                actualDatabase,
                "拒绝清理非专用测试数据库"
        );

        TransactionTemplate transaction =
                new TransactionTemplate(transactionManager);

        transaction.executeWithoutResult(status -> {

            jdbcTemplate.update(
                    "DELETE FROM user_locations"
            );

            jdbcTemplate.update(
                    "DELETE FROM geo_region_aliases"
            );

            jdbcTemplate.update(
                    "UPDATE geo_regions SET parent_id = NULL"
            );

            jdbcTemplate.update(
                    "DELETE FROM geo_regions"
            );

            jdbcTemplate.update("""
                    UPDATE geo_dataset_state
                    SET dataset_version = NULL,
                        dataset_sha256 = NULL,
                        region_count = 0,
                        alias_count = 0,
                        imported_at = NULL
                    WHERE id = 1
                    """);
        });
    }

    @Test
    void shouldImportDatasetForFirstTime() {

        GeoRegionImportResult result =
                importService.importDataset(
                        createDataset(VERSION_1, true)
                );

        assertFalse(result.skipped());

        assertEquals(4L, result.sourceRegionCount());
        assertEquals(4L, result.databaseRegionCount());
        assertEquals(4L, result.versionRegionCount());
        assertEquals(2L, result.selectableRegionCount());
        assertEquals(3L, result.parentRelationCount());

        assertEquals(
                result.sourceAliasCount(),
                result.databaseAliasCount()
        );

        assertEquals(
                VERSION_1,
                currentVersion()
        );

        assertEquals(
                regionId(PROVINCE_KEY),
                parentId(CITY_KEY)
        );

        assertEquals(
                regionId(CITY_KEY),
                parentId(DISTRICT_KEY)
        );
    }

    @Test
    void shouldDeduplicateNormalizedAliases() {

        importService.importDataset(
                createDataset(VERSION_1, true)
        );

        Long count = jdbcTemplate.queryForObject(
                """
                SELECT COUNT(*)
                FROM geo_region_aliases
                WHERE region_id = ?
                  AND normalized_alias = ?
                """,
                Long.class,
                regionId(CITY_KEY),
                "shenzhen"
        );

        assertEquals(1L, count);
    }

    @Test
    void shouldSkipSameVersion() {

        GeoDataset dataset =
                createDataset(VERSION_1, true);

        GeoRegionImportResult first =
                importService.importDataset(dataset);

        Long originalCityId = regionId(CITY_KEY);

        List<Long> originalAliasIds =
                jdbcTemplate.queryForList(
                        """
                        SELECT id
                        FROM geo_region_aliases
                        ORDER BY id
                        """,
                        Long.class
                );

        GeoRegionImportResult second =
                importService.importDataset(dataset);

        assertFalse(first.skipped());
        assertTrue(second.skipped());

        assertEquals(
                originalCityId,
                regionId(CITY_KEY)
        );

        assertEquals(
                originalAliasIds,
                jdbcTemplate.queryForList(
                        """
                        SELECT id
                        FROM geo_region_aliases
                        ORDER BY id
                        """,
                        Long.class
                )
        );
    }

    @Test
    void shouldRejectSameVersionWithDifferentFingerprint() {

        importService.importDataset(
                createDataset(VERSION_1, true)
        );

        GeoDataset conflictingDataset =
                createDataset(VERSION_1, false);

        assertThrows(
                IllegalStateException.class,
                () -> importService.importDataset(
                        conflictingDataset
                )
        );

        assertEquals(4L, countRegions());
        assertEquals(VERSION_1, currentVersion());
    }

    @Test
    void shouldRejectOlderVersion() {

        importService.importDataset(
                createDataset(VERSION_2, true)
        );

        assertThrows(
                IllegalStateException.class,
                () -> importService.importDataset(
                        createDataset(VERSION_1, true)
                )
        );

        assertEquals(
                VERSION_2,
                currentVersion()
        );
    }

    @Test
    void shouldUpdateDatasetAndPreserveRegionIds() {

        importService.importDataset(
                createDataset(VERSION_1, true)
        );

        Long originalCityId = regionId(CITY_KEY);
        Long originalDistrictId = regionId(DISTRICT_KEY);

        GeoRegionImportResult result =
                importService.importDataset(
                        createDataset(VERSION_2, false)
                );

        assertFalse(result.skipped());

        assertEquals(3L, result.sourceRegionCount());
        assertEquals(4L, result.databaseRegionCount());
        assertEquals(3L, result.versionRegionCount());
        assertEquals(1L, result.selectableRegionCount());

        assertEquals(
                1L,
                result.disabledHistoricalRegionCount()
        );

        assertEquals(
                originalCityId,
                regionId(CITY_KEY)
        );

        assertEquals(
                originalDistrictId,
                regionId(DISTRICT_KEY)
        );

        assertFalse(
                jdbcTemplate.queryForObject(
                        """
                        SELECT enabled
                        FROM geo_regions
                        WHERE id = ?
                        """,
                        Boolean.class,
                        originalDistrictId
                )
        );

        assertFalse(
                jdbcTemplate.queryForObject(
                        """
                        SELECT selectable
                        FROM geo_regions
                        WHERE id = ?
                        """,
                        Boolean.class,
                        originalDistrictId
                )
        );

        assertEquals(
                VERSION_2,
                currentVersion()
        );
    }

    @Test
    void shouldPreserveUserLocationWhenRegionIsDisabled() {

        importService.importDataset(
                createDataset(VERSION_1, true)
        );

        Long districtId =
                regionId(DISTRICT_KEY);

        String email =
                "geo-test-" + UUID.randomUUID()
                        + "@example.invalid";

        jdbcTemplate.update(
                """
                INSERT INTO users (
                    email,
                    password_hash
                )
                VALUES (?, ?)
                """,
                email,
                "test-only-not-a-real-password"
        );

        Long userId = jdbcTemplate.queryForObject(
                """
                SELECT id
                FROM users
                WHERE email = ?
                """,
                Long.class,
                email
        );

        try {

            jdbcTemplate.update(
                    """
                    INSERT INTO user_locations (
                        user_id,
                        region_id
                    )
                    VALUES (?, ?)
                    """,
                    userId,
                    districtId
            );

            importService.importDataset(
                    createDataset(VERSION_2, false)
            );

            Long actualRegionId =
                    jdbcTemplate.queryForObject(
                            """
                            SELECT region_id
                            FROM user_locations
                            WHERE user_id = ?
                            """,
                            Long.class,
                            userId
                    );

            assertEquals(
                    districtId,
                    actualRegionId
            );

        } finally {

            jdbcTemplate.update(
                    "DELETE FROM users WHERE id = ?",
                    userId
            );
        }
    }

    @Test
    void shouldRollbackFailedImport() {

        GeoDataset original =
                createDataset(VERSION_1, true);

        importService.importDataset(original);

        Long originalCityId =
                regionId(CITY_KEY);

        Long originalAliasCount =
                countAliases();

        List<Long> originalAliasIds =
                jdbcTemplate.queryForList(
                        """
                        SELECT id
                        FROM geo_region_aliases
                        ORDER BY id
                        """,
                        Long.class
                );

        GeoDataset next =
                createDataset(VERSION_2, true);

        List<GeoRegionImportRow> invalidRows =
                new ArrayList<>(next.regions());

        GeoRegionImportRow city =
                invalidRows.get(2);

        // 故意构造超过允许长度的别名。
        // 区域及父级写入后，别名构建阶段应抛出异常。
        invalidRows.set(
                2,
                new GeoRegionImportRow(
                        city.regionKey(),
                        city.parentKey(),
                        city.level(),
                        city.countryCode(),
                        city.admin1Code(),
                        city.admin2Code(),
                        city.admin3Code(),
                        city.administrativeCode(),
                        city.administrativeType(),
                        city.source(),
                        city.sourceId(),
                        city.name(),
                        city.nameZh(),
                        city.nameEn(),
                        List.of("x".repeat(513)),
                        city.latitude(),
                        city.longitude(),
                        city.timezone(),
                        city.population(),
                        city.featureCode(),
                        city.selectable(),
                        city.enabled()
                )
        );

        GeoDataset invalidDataset =
                new GeoDataset(
                        next.metadata(),
                        invalidRows
                );

        assertThrows(
                IllegalArgumentException.class,
                () -> importService.importDataset(
                        invalidDataset
                )
        );

        assertEquals(
                VERSION_1,
                currentVersion()
        );

        assertEquals(4L, countRegions());

        assertEquals(
                originalAliasCount,
                countAliases()
        );

        assertEquals(
                originalCityId,
                regionId(CITY_KEY)
        );

        assertEquals(
                originalAliasIds,
                jdbcTemplate.queryForList(
                        """
                        SELECT id
                        FROM geo_region_aliases
                        ORDER BY id
                        """,
                        Long.class
                )
        );

        Long updatedRegionCount =
                jdbcTemplate.queryForObject(
                        """
                        SELECT COUNT(*)
                        FROM geo_regions
                        WHERE dataset_version = ?
                        """,
                        Long.class,
                        VERSION_2
                );

        assertEquals(0L, updatedRegionCount);
    }

    @Test
    void shouldSerializeConcurrentImports() throws Exception {

        GeoDataset dataset =
                createDataset(VERSION_1, true);

        ExecutorService executor =
                Executors.newFixedThreadPool(2);

        CountDownLatch ready =
                new CountDownLatch(2);

        CountDownLatch start =
                new CountDownLatch(1);

        try {

            Future<GeoRegionImportResult> first =
                    executor.submit(() -> {

                        ready.countDown();

                        if (!start.await(
                                10,
                                TimeUnit.SECONDS
                        )) {
                            throw new IllegalStateException(
                                    "并发测试启动超时"
                            );
                        }

                        return importService.importDataset(
                                dataset
                        );
                    });

            Future<GeoRegionImportResult> second =
                    executor.submit(() -> {

                        ready.countDown();

                        if (!start.await(
                                10,
                                TimeUnit.SECONDS
                        )) {
                            throw new IllegalStateException(
                                    "并发测试启动超时"
                            );
                        }

                        return importService.importDataset(
                                dataset
                        );
                    });

            assertTrue(
                    ready.await(10, TimeUnit.SECONDS)
            );

            start.countDown();

            GeoRegionImportResult firstResult =
                    first.get(60, TimeUnit.SECONDS);

            GeoRegionImportResult secondResult =
                    second.get(60, TimeUnit.SECONDS);

            // 两次导入中必须恰好一次执行，
            // 另一次读取最新版本后跳过。
            assertNotEquals(
                    firstResult.skipped(),
                    secondResult.skipped()
            );

            assertEquals(4L, countRegions());

            assertEquals(
                    VERSION_1,
                    currentVersion()
            );

        } finally {

            start.countDown();

            executor.shutdownNow();

            assertTrue(
                    executor.awaitTermination(
                            60,
                            TimeUnit.SECONDS
                    )
            );
        }
    }

    @Test
    void shouldImportCompleteRealDataset() throws Exception {

        Path directory = Path.of(
                "..",
                "data",
                "geonames"
        ).toAbsolutePath().normalize();

        GeoDataset dataset =
                new GeoDatasetLoader().load(directory);

        GeoRegionImportResult result =
                importService.importDataset(dataset);

        assertFalse(result.skipped());

        assertEquals(
                36670L,
                result.databaseRegionCount()
        );

        assertEquals(
                32615L,
                result.selectableRegionCount()
        );

        assertEquals(
                36420L,
                result.parentRelationCount()
        );

        assertEquals(
                result.sourceAliasCount(),
                result.databaseAliasCount()
        );

        assertNotNull(
                regionId(DISTRICT_KEY)
        );

        GeoRegionImportResult repeated =
                importService.importDataset(dataset);

        assertTrue(repeated.skipped());

        System.out.println(
                "完整地理数据导入结果：" + result
        );

        System.out.println(
                "重复导入结果：" + repeated
        );
    }

    @Test
    void shouldRunIndependentApplicationAndRepeatImport() {
        Path directory = Path.of("..", "data", "geonames").toAbsolutePath().normalize();
        runIndependentImport(directory);

        assertEquals(36670L, countRegions());
        assertEquals(VERSION_1, currentVersion());
        Long districtId = regionId(DISTRICT_KEY);
        long aliasCount = countAliases();
        assertTrue(aliasCount > 0);
        Long firstAliasId = jdbcTemplate.queryForObject(
                "SELECT MIN(id) FROM geo_region_aliases", Long.class);

        runIndependentImport(directory);

        assertEquals(36670L, countRegions());
        assertEquals(VERSION_1, currentVersion());
        assertEquals(districtId, regionId(DISTRICT_KEY));
        assertEquals(aliasCount, countAliases());
        assertEquals(firstAliasId, jdbcTemplate.queryForObject(
                "SELECT MIN(id) FROM geo_region_aliases", Long.class));
    }

    private void runIndependentImport(Path directory) {
        var application = GeoImportApplication.createApplication();
        var environment = new StandardEnvironment();
        environment.getPropertySources().remove(StandardEnvironment.SYSTEM_ENVIRONMENT_PROPERTY_SOURCE_NAME);
        environment.getPropertySources().remove(StandardEnvironment.SYSTEM_PROPERTIES_PROPERTY_SOURCE_NAME);
        environment.getPropertySources().addFirst(new MapPropertySource("geo-test-database", Map.of(
                "DB_URL", "jdbc:mysql://127.0.0.1:3306/" + TEST_DATABASE
                        + "?serverTimezone=UTC&characterEncoding=UTF-8",
                "DB_USERNAME", Objects.requireNonNull(System.getenv("HP_GEO_TEST_DB_USER")),
                "DB_PASSWORD", Objects.requireNonNull(System.getenv("HP_GEO_TEST_DB_PASSWORD"))
        )));
        application.setEnvironment(environment);
        try (var context = application.run("--geo-directory=" + directory,
                "--geo-database=" + TEST_DATABASE, "--geo-confirm=IMPORT")) {
            assertNotNull(context.getBean(GeoImportService.class));
        }
    }

    // =====================================================
    // 测试数据构建
    // =====================================================

    private GeoDataset createDataset(
            String version,
            boolean includeDistrict
    ) {

        List<GeoRegionImportRow> rows =
                new ArrayList<>();

        rows.add(
                new GeoRegionImportRow(
                        COUNTRY_KEY,
                        null,
                        "COUNTRY",
                        "CN",
                        null,
                        null,
                        null,
                        null,
                        null,
                        "GEONAMES",
                        "1814991",
                        "中国",
                        "中国",
                        "China",
                        List.of("China", "CHINA"),
                        null,
                        null,
                        null,
                        null,
                        "PCLI",
                        false,
                        true
                )
        );

        rows.add(
                new GeoRegionImportRow(
                        PROVINCE_KEY,
                        COUNTRY_KEY,
                        "PROVINCE",
                        "CN",
                        "30",
                        null,
                        null,
                        "440000",
                        "PROVINCE",
                        "CN_ADMIN",
                        "440000",
                        "广东省",
                        "广东省",
                        "Guangdong",
                        List.of("广东", "Guangdong"),
                        23.13,
                        113.26,
                        "Asia/Shanghai",
                        null,
                        "ADM1",
                        false,
                        true
                )
        );

        rows.add(
                new GeoRegionImportRow(
                        CITY_KEY,
                        PROVINCE_KEY,
                        "CITY",
                        "CN",
                        "30",
                        null,
                        null,
                        "440300",
                        "PREFECTURE_LEVEL_CITY",
                        "CN_ADMIN",
                        "440300",
                        "深圳市",
                        "深圳市",
                        "Shenzhen",
                        List.of(
                                "深圳",
                                "Shenzhen",
                                " SHENZHEN ",
                                "ＳＨＥＮＺＨＥＮ"
                        ),
                        22.54,
                        114.06,
                        "Asia/Shanghai",
                        null,
                        "ADM2",
                        true,
                        true
                )
        );

        if (includeDistrict) {

            rows.add(
                    new GeoRegionImportRow(
                            DISTRICT_KEY,
                            CITY_KEY,
                            "DISTRICT",
                            "CN",
                            "30",
                            null,
                            null,
                            "440307",
                            "MUNICIPAL_DISTRICT",
                            "CN_ADMIN",
                            "440307",
                            "龙岗区",
                            "龙岗区",
                            "Longgang District",
                            List.of(
                                    "龙岗",
                                    "Longgang"
                            ),
                            22.72,
                            114.25,
                            "Asia/Shanghai",
                            null,
                            "ADM3",
                            true,
                            true
                    )
            );
        }

        Map<String, GeoDatasetMetadata.DataFileMetadata> files =
                new HashMap<>();

        files.put(
                "countries.json",
                new GeoDatasetMetadata.DataFileMetadata(
                        100L,
                        "a".repeat(64)
                )
        );

        files.put(
                "provinces.json",
                new GeoDatasetMetadata.DataFileMetadata(
                        100L,
                        "b".repeat(64)
                )
        );

        files.put(
                "cities.json",
                new GeoDatasetMetadata.DataFileMetadata(
                        100L,
                        "c".repeat(64)
                )
        );

        files.put(
                "districts.json",
                new GeoDatasetMetadata.DataFileMetadata(
                        includeDistrict ? 100L : 2L,
                        includeDistrict
                                ? "d".repeat(64)
                                : "e".repeat(64)
                )
        );

        GeoDatasetMetadata metadata =
                new GeoDatasetMetadata(
                        version,
                        "1.0.0",
                        "WGS84 (EPSG:4326)",
                        files
                );

        return new GeoDataset(
                metadata,
                rows
        );
    }

    // =====================================================
    // 数据库查询辅助方法
    // =====================================================

    private Long regionId(String regionKey) {

        return jdbcTemplate.queryForObject(
                """
                SELECT id
                FROM geo_regions
                WHERE region_key = ?
                """,
                Long.class,
                regionKey
        );
    }

    private Long parentId(String regionKey) {

        return jdbcTemplate.queryForObject(
                """
                SELECT parent_id
                FROM geo_regions
                WHERE region_key = ?
                """,
                Long.class,
                regionKey
        );
    }

    private long countRegions() {

        return Objects.requireNonNull(
                jdbcTemplate.queryForObject(
                        "SELECT COUNT(*) FROM geo_regions",
                        Long.class
                )
        );
    }

    private long countAliases() {

        return Objects.requireNonNull(
                jdbcTemplate.queryForObject(
                        "SELECT COUNT(*) FROM geo_region_aliases",
                        Long.class
                )
        );
    }

    private String currentVersion() {

        return jdbcTemplate.queryForObject(
                """
                SELECT dataset_version
                FROM geo_dataset_state
                WHERE id = 1
                """,
                String.class
        );
    }
}
