package com.healthpilot.server.geo.importer.support;

import java.text.Normalizer;
import java.util.Locale;
import java.util.regex.Pattern;

/**
 * 地理区域搜索名称规范化工具。
 *
 * 数据导入和后续搜索接口必须使用相同的规范化规则。
 */
public final class GeoAliasNormalizer {

    private static final int MAX_LENGTH = 512;

    /**
     * 匹配连续的 Unicode 空白字符。
     */
    private static final Pattern WHITESPACE_PATTERN =
            Pattern.compile(
                    "\\s+",
                    Pattern.UNICODE_CHARACTER_CLASS
            );

    private GeoAliasNormalizer() {
    }

    /**
     * 将原始名称转换为统一的搜索名称。
     */
    public static String normalize(String value) {

        if (value == null) {
            return "";
        }

        // Unicode 兼容性规范化
        String normalized = Normalizer.normalize(
                value,
                Normalizer.Form.NFKC
        );

        // 合并连续空白字符
        normalized = WHITESPACE_PATTERN
                .matcher(normalized)
                .replaceAll(" ")
                .strip();

        // 使用与系统语言无关的小写转换
        normalized = normalized.toLowerCase(
                Locale.ROOT
        );

        // 再次规范化，处理大小写转换产生的字符组合
        normalized = Normalizer.normalize(
                normalized,
                Normalizer.Form.NFKC
        );

        if (normalized.codePointCount(
                0,
                normalized.length()
        ) > MAX_LENGTH) {

            throw new IllegalArgumentException(
                    "规范化后的地理区域名称超出长度限制"
            );
        }

        return normalized;
    }
}