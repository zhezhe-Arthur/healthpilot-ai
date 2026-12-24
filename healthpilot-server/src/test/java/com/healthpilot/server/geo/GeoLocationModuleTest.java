package com.healthpilot.server.geo;

import com.jayway.jsonpath.JsonPath;

import com.healthpilot.server.geo.importer.support.GeoAliasNormalizer;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.boot.webmvc.test.autoconfigure.MockMvcPrint;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.transaction.annotation.Transactional;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * 地理区域查询、级联与关键词搜索集中验收。
 *
 * 只使用 healthpilot_test_db，并在事务内写入最小化测试样本，
 * 测试结束由事务回滚，不触碰正式地理数据。
 */
@SpringBootTest
@AutoConfigureMockMvc(print = MockMvcPrint.NONE)
@Transactional
class GeoLocationModuleTest {

    private static final String COUNTRIES = "/api/v1/geo/countries";

    private static final String REGION = "/api/v1/geo/regions/{id}";

    private static final String CHILDREN = "/api/v1/geo/regions/{id}/children";

    private static final String SEARCH = "/api/v1/geo/regions/search";

    private static final String DATASET = "geo-location-module-test";

    @Autowired
    private MockMvc mvc;

    @Autowired
    private JdbcTemplate db;

    // 测试样本区域 ID
    private long cn;

    private long gd;

    private long shenzhen;

    private long guangzhou;

    private long dongguan;

    private long nanshan;

    private long zhuhai;

    private long japan;

    private long tokyo;

    @BeforeEach
    void seed() {

        assertEquals(
                "healthpilot_test_db",
                db.queryForObject("SELECT DATABASE()", String.class),
                "集成测试必须连接测试库"
        );

        cn = insertRegion(
                "test-geo-cn", null, "COUNTRY", "CN",
                "China", "中国", "China",
                null, null, null, 1400000000L, false, true
        );

        gd = insertRegion(
                "test-geo-cn-gd", cn, "PROVINCE", "CN",
                "Guangdong", "广东省", "Guangdong",
                null, null, null, 126012510L, false, true
        );

        shenzhen = insertRegion(
                "test-geo-cn-gd-sz", gd, "CITY", "CN",
                "Shenzhen", "深圳市", "Shenzhen",
                22.5455, 114.0545, "Asia/Shanghai",
                17560061L, true, true
        );

        guangzhou = insertRegion(
                "test-geo-cn-gd-gz", gd, "CITY", "CN",
                "Guangzhou", "广州市", "Guangzhou",
                23.1291, 113.2644, "Asia/Shanghai",
                18676605L, true, true
        );

        dongguan = insertRegion(
                "test-geo-cn-gd-dg", gd, "CITY", "CN",
                "Dongguan", "东莞市", "Dongguan",
                23.0207, 113.7518, "Asia/Shanghai",
                10466625L, true, true
        );

        nanshan = insertRegion(
                "test-geo-cn-gd-sz-ns", shenzhen, "DISTRICT", "CN",
                "Nanshan", "南山区", "Nanshan",
                22.5333, 113.9304, "Asia/Shanghai",
                1810000L, true, true
        );

        // 已停用区域：停用时不可选择。
        zhuhai = insertRegion(
                "test-geo-cn-gd-zh", gd, "CITY", "CN",
                "Zhuhai", "珠海市", "Zhuhai",
                22.2707, 113.5767, "Asia/Shanghai",
                2439585L, false, false
        );

        japan = insertRegion(
                "test-geo-jp", null, "COUNTRY", "JP",
                "Japan", "日本", "Japan",
                null, null, null, 125700000L, false, true
        );

        tokyo = insertRegion(
                "test-geo-jp-tokyo", japan, "CITY", "JP",
                "Tokyo", "东京", "Tokyo",
                35.6895, 139.6917, "Asia/Tokyo",
                13960000L, true, true
        );

        insertAlias(shenzhen, "深圳");
        insertAlias(shenzhen, "Shenzhen");
        insertAlias(shenzhen, "鹏城");

        insertAlias(guangzhou, "广州");
        insertAlias(guangzhou, "Guangzhou");

        insertAlias(dongguan, "东莞");
        insertAlias(dongguan, "Dongguan");

        insertAlias(nanshan, "南山区");
        insertAlias(nanshan, "Nanshan");

        insertAlias(zhuhai, "珠海");

        insertAlias(tokyo, "东京");
        insertAlias(tokyo, "Tokyo");

        // 国家与省级区域不参与选择，但仍可能有名称别名。
        insertAlias(cn, "中国");
        insertAlias(gd, "广东省");
    }

    // ==========================================
    // 1. 国家及地区列表
    // ==========================================

    @Test
    void listsCountriesOnly() throws Exception {

        List<Map<String, Object>> data = list(get(COUNTRIES));

        Map<String, Object> country = find(data, "test-geo-cn");

        assertNotNull(country, "测试国家必须出现在国家列表中");

        assertEquals("COUNTRY", country.get("level"));

        assertEquals("中国", country.get("displayName"));

        assertEquals("CN", country.get("countryCode"));

        assertEquals(Boolean.FALSE, country.get("selectable"));

        assertEquals(Boolean.TRUE, country.get("hasChildren"));

        Map<String, Object> jp = find(data, "test-geo-jp");

        assertNotNull(jp);

        assertEquals(Boolean.TRUE, jp.get("hasChildren"));

        for (Map<String, Object> item : data) {

            assertEquals("COUNTRY", item.get("level"));

            // 简要响应不暴露停用状态与数据版本等内部字段。
            assertFalse(item.containsKey("enabled"));
            assertFalse(item.containsKey("datasetVersion"));
        }
    }

    // ==========================================
    // 2. 级联查询
    // ==========================================

    @Test
    void cascadesFromCountryToDistrict() throws Exception {

        List<Map<String, Object>> provinces = list(get(CHILDREN, cn));

        assertEquals(1, provinces.size());

        assertEquals("test-geo-cn-gd", provinces.get(0).get("regionKey"));

        // 省级区域不可选择，但存在有效城市。
        assertEquals(Boolean.FALSE, provinces.get(0).get("selectable"));

        assertEquals(Boolean.TRUE, provinces.get(0).get("hasChildren"));

        assertEquals(
                List.of("test-geo-cn-gd-dg", "test-geo-cn-gd-gz", "test-geo-cn-gd-sz"),
                keys(list(get(CHILDREN, gd))),
                "城市按名称排序，且已停用区域不得出现"
        );

        List<Map<String, Object>> districts = list(get(CHILDREN, shenzhen));

        assertEquals(List.of("test-geo-cn-gd-sz-ns"), keys(districts));

        assertEquals(Boolean.FALSE, districts.get(0).get("hasChildren"));

        assertEquals(0, list(get(CHILDREN, tokyo)).size());

        assertEquals(0, list(get(CHILDREN, nanshan)).size());
    }

    @Test
    void rejectsCascadeOfDisabledOrUnknownRegion() throws Exception {

        mvc.perform(get(CHILDREN, zhuhai)).andExpect(status().isNotFound());

        mvc.perform(get(CHILDREN, 999_999_999L)).andExpect(status().isNotFound());

        mvc.perform(get(CHILDREN, 0)).andExpect(status().isBadRequest());

        mvc.perform(get(CHILDREN, -3)).andExpect(status().isBadRequest());
    }

    // ==========================================
    // 3. 关键词搜索
    // ==========================================

    @Test
    void searchesChineseEnglishAndAlias() throws Exception {

        for (String keyword : List.of("深圳", "深圳市", "shenzhen", "SHENZHEN", "鹏城", " 深圳 ")) {

            List<Map<String, Object>> results = search(keyword, 20);

            assertFalse(results.isEmpty(), "关键词应命中：" + keyword);

            assertEquals(
                    "test-geo-cn-gd-sz",
                    regionKey(results.get(0)),
                    "关键词应优先命中深圳：" + keyword
            );
        }

        assertEquals(
                "test-geo-cn-gd-sz-ns",
                regionKey(search("nanshan", 20).get(0))
        );

        assertEquals(
                "test-geo-jp-tokyo",
                regionKey(search("东京", 20).get(0))
        );
    }

    @Test
    void searchSupportsPrefixAndSkipsDisabled() throws Exception {

        List<Map<String, Object>> prefix = search("深", 20);

        assertEquals(List.of("test-geo-cn-gd-sz"), regionKeys(prefix));

        assertTrue(search("珠海", 20).isEmpty(), "已停用区域不得出现在搜索结果中");

        assertTrue(search("不存在的地名", 20).isEmpty());
    }

    @Test
    void searchReturnsCountriesAndProvincesButMarksThemUnselectable() throws Exception {

        // 国家与省级区域允许查询与展示，但响应中标明不可选择。
        Map<String, Object> country = regionMap(search("中国", 20).get(0));

        assertEquals("test-geo-cn", country.get("regionKey"));

        assertEquals("COUNTRY", country.get("level"));

        assertEquals(Boolean.FALSE, country.get("selectable"));

        Map<String, Object> province = regionMap(search("广东省", 20).get(0));

        assertEquals("test-geo-cn-gd", province.get("regionKey"));

        assertEquals("PROVINCE", province.get("level"));

        assertEquals(Boolean.FALSE, province.get("selectable"));

        // 城市与区县可选择。
        assertEquals(
                Boolean.TRUE,
                regionMap(search("深圳", 20).get(0)).get("selectable")
        );

        // 已停用区域仍不得被搜索返回。
        assertTrue(search("珠海", 20).isEmpty(), "已停用区域不得出现在搜索结果中");
    }

    @Test
    void searchHonoursLimitAndDeduplicates() throws Exception {

        List<Map<String, Object>> limited = search("东", 1);

        assertEquals(1, limited.size(), "limit 必须限制返回数量");

        List<String> all = regionKeys(search("东", 20));

        assertEquals(2, all.size(), "东莞与东京都应被前缀命中");

        assertEquals(
                all.size(),
                all.stream().distinct().count(),
                "同一区域不得重复返回"
        );

        assertEquals(
                regionKeys(search("深圳", 50)).size(),
                regionKeys(search("深圳", 50)).stream().distinct().count()
        );
    }

    // ==========================================
    // 4. 区域详情
    // ==========================================

    @Test
    void returnsDetailWithCoordinatesTimezoneAndPath() throws Exception {

        Map<String, Object> detail = map(get(REGION, shenzhen));

        assertEquals(22.5455, number(detail.get("latitude")), 1e-9);

        assertEquals(114.0545, number(detail.get("longitude")), 1e-9);

        assertEquals("Asia/Shanghai", detail.get("timezone"));

        assertEquals("中国 / 广东省 / 深圳市", detail.get("fullName"));

        List<Map<String, Object>> path = list(detail.get("path"));

        assertEquals(3, path.size());

        assertEquals("COUNTRY", path.get(0).get("level"));

        assertEquals("PROVINCE", path.get(1).get("level"));

        assertEquals("CITY", path.get(2).get("level"));

        assertEquals("深圳市", path.get(2).get("displayName"));

        assertEquals(Boolean.TRUE, regionMap(detail).get("selectable"));

        assertEquals(Boolean.TRUE, regionMap(detail).get("hasChildren"));
    }

    @Test
    void buildsFullPathForDistrictAndOtherCountry() throws Exception {

        Map<String, Object> district = map(get(REGION, nanshan));

        assertEquals(
                "中国 / 广东省 / 深圳市 / 南山区",
                district.get("fullName")
        );

        assertEquals(4, list(district.get("path")).size());

        assertEquals(Boolean.FALSE, regionMap(district).get("hasChildren"));

        Map<String, Object> city = map(get(REGION, tokyo));

        assertEquals("日本 / 东京", city.get("fullName"));

        assertEquals("Asia/Tokyo", city.get("timezone"));
    }

    @Test
    void rejectsInvalidRegionIdAndDisabledRegion() throws Exception {

        mvc.perform(get(REGION, 0)).andExpect(status().isBadRequest());

        mvc.perform(get(REGION, -1)).andExpect(status().isBadRequest());

        mvc.perform(get(REGION, 999_999_999L)).andExpect(status().isNotFound());

        mvc.perform(get(REGION, zhuhai)).andExpect(status().isNotFound());

        mvc.perform(get("/api/v1/geo/regions/not-a-number"))
                .andExpect(status().isBadRequest());
    }

    // ==========================================
    // 5. 参数校验
    // ==========================================

    @Test
    void rejectsInvalidSearchArguments() throws Exception {

        mvc.perform(get(SEARCH).param("keyword", " "))
                .andExpect(status().isBadRequest());

        mvc.perform(get(SEARCH).param("keyword", ""))
                .andExpect(status().isBadRequest());

        mvc.perform(get(SEARCH)).andExpect(status().isBadRequest());

        mvc.perform(get(SEARCH).param("keyword", "深".repeat(101)))
                .andExpect(status().isBadRequest());

        mvc.perform(get(SEARCH).param("keyword", "深圳").param("limit", "0"))
                .andExpect(status().isBadRequest());

        mvc.perform(get(SEARCH).param("keyword", "深圳").param("limit", "51"))
                .andExpect(status().isBadRequest());

        mvc.perform(get(SEARCH).param("keyword", "深圳").param("limit", "abc"))
                .andExpect(status().isBadRequest());

        // 100 个字符刚好在允许范围内。
        mvc.perform(get(SEARCH).param("keyword", "深".repeat(100)))
                .andExpect(status().isOk());
    }

    @Test
    void normalizesKeywordLikeImporter() {

        assertEquals("shenzhen", GeoAliasNormalizer.normalize("  ShenZhen "));

        assertEquals("深圳市", GeoAliasNormalizer.normalize("深圳市"));

        assertEquals("", GeoAliasNormalizer.normalize(null));

        // 全角字符按 NFKC 折叠。
        assertEquals("shenzhen", GeoAliasNormalizer.normalize("ｓｈｅｎｚｈｅｎ"));

        assertEquals("a b", GeoAliasNormalizer.normalize("a \t\n b"));
    }

    // ==========================================
    // 6. 测试辅助方法
    // ==========================================

    private long insertRegion(
            String regionKey,
            Long parentId,
            String level,
            String countryCode,
            String name,
            String nameZh,
            String nameEn,
            Double latitude,
            Double longitude,
            String timezone,
            Long population,
            boolean selectable,
            boolean enabled
    ) {

        db.update("""
                INSERT INTO geo_regions (
                    region_key, parent_id, level, country_code,
                    source, name, name_zh, name_en,
                    latitude, longitude, timezone, population,
                    selectable, enabled, dataset_version
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                regionKey, parentId, level, countryCode,
                "TEST", name, nameZh, nameEn,
                latitude, longitude, timezone, population,
                selectable, enabled, DATASET
        );

        return db.queryForObject(
                "SELECT id FROM geo_regions WHERE region_key = ?",
                Long.class,
                regionKey
        );
    }

    private void insertAlias(long regionId, String alias) {

        db.update("""
                INSERT INTO geo_region_aliases (
                    region_id, alias, normalized_alias
                ) VALUES (?,?,?)
                """,
                regionId, alias, GeoAliasNormalizer.normalize(alias)
        );
    }

    private List<Map<String, Object>> list(
            org.springframework.test.web.servlet.request
                    .MockHttpServletRequestBuilder request
    ) throws Exception {

        return listOf(body(request));
    }

    private Map<String, Object> map(
            org.springframework.test.web.servlet.request
                    .MockHttpServletRequestBuilder request
    ) throws Exception {

        return JsonPath.read(body(request), "$.data");
    }

    private List<Map<String, Object>> search(String keyword, int limit) throws Exception {

        return list(get(SEARCH).param("keyword", keyword)
                .param("limit", String.valueOf(limit)));
    }

    private String body(
            org.springframework.test.web.servlet.request
                    .MockHttpServletRequestBuilder request
    ) throws Exception {

        String body = mvc.perform(request)
                .andExpect(status().isOk())
                .andReturn().getResponse().getContentAsString();

        Integer code = JsonPath.read(body, "$.code");

        assertEquals(0, code.intValue());

        return body;
    }

    @SuppressWarnings("unchecked")
    private static List<Map<String, Object>> listOf(String body) {

        return JsonPath.read(body, "$.data");
    }

    @SuppressWarnings("unchecked")
    private static List<Map<String, Object>> list(Object value) {

        return (List<Map<String, Object>>) value;
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> regionMap(Map<String, Object> item) {

        return (Map<String, Object>) item.get("region");
    }

    private static double number(Object value) {

        return ((Number) value).doubleValue();
    }

    private static Map<String, Object> find(
            List<Map<String, Object>> list,
            String regionKey
    ) {

        for (Map<String, Object> item : list) {

            if (regionKey.equals(item.get("regionKey"))) {

                return item;
            }
        }

        return null;
    }

    private static List<String> keys(List<Map<String, Object>> list) {

        List<String> keys = new ArrayList<>();

        for (Map<String, Object> item : list) {

            keys.add((String) item.get("regionKey"));
        }

        return keys;
    }

    private static List<String> regionKeys(List<Map<String, Object>> results) {

        List<String> keys = new ArrayList<>();

        for (Map<String, Object> item : results) {

            keys.add(regionKey(item));
        }

        return keys;
    }

    private static String regionKey(Map<String, Object> item) {

        return (String) regionMap(item).get("regionKey");
    }
}
