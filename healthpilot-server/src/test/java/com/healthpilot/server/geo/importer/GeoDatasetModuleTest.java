package com.healthpilot.server.geo.importer;

import com.healthpilot.server.geo.importer.dto.GeoDataset;
import com.healthpilot.server.geo.importer.dto.GeoRegionImportRow;
import com.healthpilot.server.geo.importer.support.GeoAliasNormalizer;
import com.healthpilot.server.geo.importer.support.GeoDatasetVersion;

import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;

import static org.junit.jupiter.api.Assertions.*;

class GeoDatasetModuleTest {

    private static Path datasetDirectory;

    private static GeoDataset dataset;

    @BeforeAll
    static void initialize() throws Exception {

        datasetDirectory = Path.of(
                "..",
                "data",
                "geonames"
        ).toAbsolutePath().normalize();

        dataset = new GeoDatasetLoader()
                .load(datasetDirectory);
    }

    @Test
    void shouldLoadCompleteDataset() {

        assertEquals(
                "2026.12.23-1",
                dataset.datasetVersion()
        );

        assertEquals(
                36670,
                dataset.size()
        );

        Map<String, Long> counts =
                dataset.regions().stream()
                        .collect(
                                Collectors.groupingBy(
                                        GeoRegionImportRow::level,
                                        Collectors.counting()
                                )
                        );

        assertEquals(250L, counts.get("COUNTRY"));
        assertEquals(3803L, counts.get("PROVINCE"));
        assertEquals(29770L, counts.get("CITY"));
        assertEquals(2847L, counts.get("DISTRICT"));

        System.out.println(
                "区域分类统计：" + counts
        );
    }

    @Test
    void shouldValidateSelectableRegions() {

        long count = dataset.regions().stream()
                .filter(region ->
                        Boolean.TRUE.equals(region.enabled())
                                && Boolean.TRUE.equals(
                                region.selectable()
                        )
                )
                .count();

        assertEquals(32615L, count);
    }

    @Test
    void shouldValidateUniqueRegionKeys() {

        long uniqueCount =
                dataset.regions().stream()
                        .map(GeoRegionImportRow::regionKey)
                        .distinct()
                        .count();

        assertEquals(
                dataset.size(),
                uniqueCount
        );
    }

    @Test
    void shouldValidateParentRelations() {

        Map<String, GeoRegionImportRow> regionMap =
                dataset.regions().stream()
                        .collect(
                                Collectors.toMap(
                                        GeoRegionImportRow::regionKey,
                                        region -> region
                                )
                        );

        long relationCount = 0;

        for (GeoRegionImportRow region : dataset.regions()) {

            if (region.parentKey() == null) {

                assertEquals(
                        "COUNTRY",
                        region.level()
                );

                continue;
            }

            GeoRegionImportRow parent =
                    regionMap.get(region.parentKey());

            assertNotNull(
                    parent,
                    region.regionKey()
            );

            assertEquals(
                    region.countryCode(),
                    parent.countryCode()
            );

            assertNotEquals(
                    region.regionKey(),
                    parent.regionKey()
            );

            relationCount++;
        }

        assertEquals(
                36420L,
                relationCount
        );
    }

    @Test
    void shouldRejectTamperedFile(
            @TempDir Path temporaryDirectory
    ) throws Exception {

        List<String> files = List.of(
                "metadata.json",
                "countries.json",
                "provinces.json",
                "cities.json",
                "districts.json"
        );

        for (String file : files) {

            Files.copy(
                    datasetDirectory.resolve(file),
                    temporaryDirectory.resolve(file)
            );
        }

        // 修改文件内容，但不修改 metadata 摘要
        Files.writeString(
                temporaryDirectory.resolve("countries.json"),
                " ",
                StandardOpenOption.APPEND
        );

        assertThrows(
                Exception.class,
                () -> new GeoDatasetLoader()
                        .load(temporaryDirectory)
        );
    }

    @Test
    void shouldCompareDatasetVersions() {

        assertEquals(
                0,
                GeoDatasetVersion.compare(
                        "2026.12.23-1",
                        "2026.12.23-1"
                )
        );

        assertTrue(
                GeoDatasetVersion.compare(
                        "2026.12.23-10",
                        "2026.12.23-2"
                ) > 0
        );

        assertTrue(
                GeoDatasetVersion.compare(
                        "2027.01.01-1",
                        "2026.12.23-99"
                ) > 0
        );

        assertTrue(
                GeoDatasetVersion.compare(
                        "2026.12.22-1",
                        "2026.12.23-1"
                ) < 0
        );
    }

    @Test
    void shouldRejectInvalidVersions() {

        List<String> invalidVersions = List.of(
                "",
                "2026-12-23",
                "2026.12.23",
                "2026.12.23-0",
                "2026.13.23-1",
                "2026.02.30-1",
                "2026.12.23-abc"
        );

        for (String version : invalidVersions) {

            assertThrows(
                    RuntimeException.class,
                    () -> GeoDatasetVersion.validate(version)
            );
        }
    }

    @Test
    void shouldGenerateStableFingerprint() {

        String first =
                GeoDatasetVersion.fingerprint(dataset);

        String second =
                GeoDatasetVersion.fingerprint(dataset);

        assertEquals(first, second);

        assertTrue(
                first.matches("[0-9a-f]{64}")
        );

        System.out.println(
                "数据集 SHA-256：" + first
        );
    }

    @Test
    void shouldNormalizeAliases() {

        assertEquals(
                "shenzhen",
                GeoAliasNormalizer.normalize(" SHENZHEN ")
        );

        assertEquals(
                "shenzhen",
                GeoAliasNormalizer.normalize("ＳＨＥＮＺＨＥＮ")
        );

        assertEquals(
                "new york",
                GeoAliasNormalizer.normalize(" New   York ")
        );

        assertEquals(
                "new york",
                GeoAliasNormalizer.normalize("New\tYork")
        );

        assertEquals(
                "深圳市",
                GeoAliasNormalizer.normalize(" 深圳市 ")
        );

        assertEquals(
                "",
                GeoAliasNormalizer.normalize(null)
        );
    }
}