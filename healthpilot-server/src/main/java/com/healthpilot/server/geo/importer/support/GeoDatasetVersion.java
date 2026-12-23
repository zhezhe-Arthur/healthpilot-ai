package com.healthpilot.server.geo.importer.support;

import com.healthpilot.server.geo.importer.dto.GeoDataset;
import com.healthpilot.server.geo.importer.dto.GeoDatasetMetadata;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.LocalDate;
import java.util.HexFormat;
import java.util.List;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 地理数据集版本比较及内容摘要工具。
 */
public final class GeoDatasetVersion {

    private static final Pattern VERSION_PATTERN =
            Pattern.compile(
                    "(\\d{4})\\.(\\d{2})\\.(\\d{2})-([1-9]\\d*)"
            );

    private static final List<String> DATA_FILES =
            List.of(
                    "countries.json",
                    "provinces.json",
                    "cities.json",
                    "districts.json"
            );

    private GeoDatasetVersion() {
    }

    /**
     * 比较两个地理数据集版本。
     */
    public static int compare(
            String first,
            String second
    ) {

        Version firstVersion = parse(first);

        Version secondVersion = parse(second);

        int dateComparison =
                firstVersion.date().compareTo(
                        secondVersion.date()
                );

        if (dateComparison != 0) {

            return dateComparison;
        }

        return Long.compare(
                firstVersion.revision(),
                secondVersion.revision()
        );
    }

    /**
     * 验证版本格式。
     */
    public static void validate(String value) {

        parse(value);
    }

    /**
     * 解析数据集版本。
     *
     * 格式：2026.12.23-1
     */
    private static Version parse(String value) {

        if (value == null) {

            throw new IllegalArgumentException(
                    "地理数据集版本不能为空"
            );
        }

        Matcher matcher =
                VERSION_PATTERN.matcher(value);

        if (!matcher.matches()) {

            throw new IllegalArgumentException(
                    "地理数据集版本格式错误：" + value
            );
        }

        LocalDate date = LocalDate.of(

                Integer.parseInt(matcher.group(1)),

                Integer.parseInt(matcher.group(2)),

                Integer.parseInt(matcher.group(3))
        );

        long revision =
                Long.parseLong(matcher.group(4));

        return new Version(
                date,
                revision
        );
    }

    /**
     * 根据已经验证过的文件摘要，
     * 计算整个地理数据集的统一摘要。
     */
    public static String fingerprint(
            GeoDataset dataset
    ) {

        GeoDatasetMetadata metadata =
                dataset.metadata();

        StringBuilder manifest =
                new StringBuilder();

        manifest.append(
                metadata.schemaVersion()
        ).append('\n');

        manifest.append(
                metadata.coordinateSystem()
        ).append('\n');

        for (String fileName : DATA_FILES) {

            GeoDatasetMetadata.DataFileMetadata file =
                    metadata.dataFiles().get(fileName);

            manifest.append(fileName)

                    .append(':')

                    .append(file.bytes())

                    .append(':')

                    .append(
                            file.sha256().toLowerCase(
                                    Locale.ROOT
                            )
                    )

                    .append('\n');
        }

        try {

            MessageDigest digest =
                    MessageDigest.getInstance("SHA-256");

            byte[] hash = digest.digest(

                    manifest.toString().getBytes(
                            StandardCharsets.UTF_8
                    )
            );

            return HexFormat.of().formatHex(hash);

        } catch (NoSuchAlgorithmException exception) {

            throw new IllegalStateException(
                    "当前 Java 环境不支持 SHA-256",
                    exception
            );
        }
    }

    private record Version(

            LocalDate date,

            long revision

    ) {
    }
}