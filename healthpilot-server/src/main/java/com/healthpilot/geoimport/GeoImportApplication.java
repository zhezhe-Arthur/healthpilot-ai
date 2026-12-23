package com.healthpilot.geoimport;

import com.healthpilot.server.geo.importer.GeoDatasetLoader;
import com.healthpilot.server.geo.importer.repository.GeoImportRepository;
import com.healthpilot.server.geo.importer.runner.GeoImportRunner;
import com.healthpilot.server.geo.importer.service.GeoImportService;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.WebApplicationType;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Import;
import org.springframework.core.env.Environment;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;
import org.springframework.jdbc.datasource.DriverManagerDataSource;
import org.springframework.transaction.annotation.EnableTransactionManagement;

import javax.sql.DataSource;
import java.util.Map;

/**
 * 独立的命令行导入容器，位于业务应用的组件扫描范围之外。
 * 只注册 JDBC、事务管理和导入组件，数据库迁移由业务服务预先完成。
 */
@Configuration(proxyBeanMethods = false)
@EnableTransactionManagement
@Import({GeoDatasetLoader.class, GeoImportRepository.class,
        GeoImportService.class, GeoImportRunner.class})
public class GeoImportApplication {

    public static void main(String[] args) {
        try (ConfigurableApplicationContext context = createApplication().run(args)) {
            // Runner 返回后事务已提交，关闭独立容器并正常退出。
        }
    }

    public static SpringApplication createApplication() {
        SpringApplication application = new SpringApplication(GeoImportApplication.class);
        application.setWebApplicationType(WebApplicationType.NONE);
        application.setDefaultProperties(Map.of(
                "spring.config.location", "classpath:/geo-import.yml",
                "spring.main.web-application-type", "none"
        ));
        return application;
    }

    @Bean
    DataSource dataSource(Environment environment) {
        String url = environment.getRequiredProperty("healthpilot.geo.datasource.url");
        String username = environment.getRequiredProperty("healthpilot.geo.datasource.username");
        String password = environment.getRequiredProperty("healthpilot.geo.datasource.password");
        return new DriverManagerDataSource(url, username, password);
    }

    @Bean
    JdbcTemplate jdbcTemplate(DataSource dataSource) {
        return new JdbcTemplate(dataSource);
    }

    @Bean
    DataSourceTransactionManager transactionManager(DataSource dataSource) {
        return new DataSourceTransactionManager(dataSource);
    }
}
