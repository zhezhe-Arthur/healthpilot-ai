package com.healthpilot.server.geo.importer.runner;

import com.healthpilot.server.geo.importer.GeoDatasetLoader;
import com.healthpilot.server.geo.importer.dto.GeoDataset;
import com.healthpilot.server.geo.importer.dto.GeoRegionImportResult;
import com.healthpilot.server.geo.importer.service.GeoImportService;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.core.env.Environment;

import javax.sql.DataSource;
import java.nio.file.Files;
import java.nio.file.Path;
import java.sql.Connection;
import java.util.List;
import java.util.Objects;

/**
 * 全球地理基础数据独立导入入口。
 *
 * 仅由独立导入容器显式注册，执行前必须确认目标数据库。
 */
public class GeoImportRunner implements ApplicationRunner {

    private static final Logger log =
            LoggerFactory.getLogger(GeoImportRunner.class);

    private final GeoDatasetLoader datasetLoader;

    private final GeoImportService importService;

    private final Environment environment;

    private final DataSource dataSource;

    public GeoImportRunner(
            GeoDatasetLoader datasetLoader,
            GeoImportService importService,
            Environment environment,
            DataSource dataSource
    ) {
        this.datasetLoader = datasetLoader;
        this.importService = importService;
        this.environment = environment;
        this.dataSource = dataSource;
    }

    @Override
    public void run(
            ApplicationArguments args
    ) throws Exception {

        long startTime = System.nanoTime();

        log.info("HealthPilot 全球地理数据导入程序");

        // 第一阶段：检查运行模式
        validateExecutionMode();

        // 第二阶段：检查命令行参数
        String directory = requireOption(
                args,
                "geo-directory"
        );

        String expectedDatabase = requireOption(
                args,
                "geo-database"
        );

        String confirmation = requireOption(
                args,
                "geo-confirm"
        );

        if (!"IMPORT".equals(confirmation)) {

            throw new IllegalArgumentException(
                    "未明确确认地理数据导入操作"
            );
        }

        // 第三阶段：检查目标数据库
        validateTargetDatabase(expectedDatabase);

        // 第四阶段：检查数据文件目录
        Path datasetDirectory =
                resolveDatasetDirectory(directory);

        log.info(
                "地理数据目录：{}",
                datasetDirectory
        );

        // 第五阶段：读取并校验数据集
        GeoDataset dataset =
                datasetLoader.load(datasetDirectory);

        log.info(
                "数据集校验完成，版本：{}，区域数量：{}",
                dataset.datasetVersion(),
                dataset.size()
        );

        // 第六阶段：执行数据库事务导入
        GeoRegionImportResult result =
                importService.importDataset(dataset);

        // Service 正常返回时，事务已经提交
        printResult(result, startTime);
    }

    /**
     * 导入程序必须运行在非 Web 模式下。
     */
    private void validateExecutionMode() {

        String webApplicationType =
                environment.getProperty(
                        "spring.main.web-application-type",
                        ""
                );

        if (!"none".equalsIgnoreCase(webApplicationType)) {

            throw new IllegalStateException(
                    "地理数据导入必须使用非 Web 运行模式"
            );
        }
    }

    /**
     * 获取必须明确指定的命令行参数。
     */
    private String requireOption(
            ApplicationArguments args,
            String optionName
    ) {

        List<String> values =
                args.getOptionValues(optionName);

        if (values == null
                || values.size() != 1
                || values.get(0).isBlank()) {

            throw new IllegalArgumentException(
                    "缺少或重复指定命令行参数：--"
                            + optionName
            );
        }

        return values.get(0).strip();
    }

    /**
     * 检查实际连接的数据库是否与预期一致。
     */
    private void validateTargetDatabase(
            String expectedDatabase
    ) throws Exception {

        try (Connection connection =
                     dataSource.getConnection()) {

            String actualDatabase =
                    connection.getCatalog();

            if (!Objects.equals(
                    expectedDatabase,
                    actualDatabase
            )) {

                throw new IllegalStateException(
                        "目标数据库不一致，预期："
                                + expectedDatabase
                                + "，实际："
                                + actualDatabase
                );
            }

            log.info(
                    "目标数据库校验通过：{}",
                    actualDatabase
            );
        }
    }

    /**
     * 解析并检查数据集目录。
     */
    private Path resolveDatasetDirectory(
            String directory
    ) throws Exception {

        Path path = Path.of(directory)
                .toAbsolutePath()
                .normalize();

        if (!Files.isDirectory(path)) {

            throw new IllegalArgumentException(
                    "地理数据目录不存在：" + path
            );
        }

        if (!Files.isReadable(path)) {

            throw new IllegalArgumentException(
                    "地理数据目录不可读取：" + path
            );
        }

        return path.toRealPath();
    }

    /**
     * 输出已经提交的数据集导入结果。
     */
    private void printResult(
            GeoRegionImportResult result,
            long startTime
    ) {

        long totalElapsedMillis =
                (System.nanoTime() - startTime)
                        / 1_000_000L;


        log.info(
                "执行结果：{}",
                result.skipped()
                        ? "相同版本，跳过导入"
                        : "导入成功"
        );

        log.info(
                "数据集版本：{}",
                result.datasetVersion()
        );

        log.info(
                "源区域数量：{}",
                result.sourceRegionCount()
        );

        log.info(
                "数据库区域总数：{}",
                result.databaseRegionCount()
        );

        log.info(
                "当前版本区域数量：{}",
                result.versionRegionCount()
        );

        log.info(
                "可选择区域数量：{}",
                result.selectableRegionCount()
        );

        log.info(
                "父子关联数量：{}",
                result.parentRelationCount()
        );

        log.info(
                "预期别名数量：{}",
                result.sourceAliasCount()
        );

        log.info(
                "实际别名数量：{}",
                result.databaseAliasCount()
        );

        log.info(
                "历史区域停用数量：{}",
                result.disabledHistoricalRegionCount()
        );

        log.info(
                "事务方法执行耗时：{} ms",
                result.elapsedMillis()
        );

        log.info(
                "导入程序总耗时：{} ms",
                totalElapsedMillis
        );

        log.info("========================================");
    }
}
