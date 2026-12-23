package com.healthpilot.geoimport;

import com.healthpilot.server.agent.client.AgentClient;
import com.healthpilot.server.auth.security.JwtService;
import com.healthpilot.server.config.SecurityConfig;
import com.healthpilot.server.geo.importer.GeoDatasetLoader;
import com.healthpilot.server.geo.importer.repository.GeoImportRepository;
import com.healthpilot.server.geo.importer.runner.GeoImportRunner;
import com.healthpilot.server.geo.importer.service.GeoImportService;
import jakarta.persistence.EntityManagerFactory;
import org.junit.jupiter.api.Test;
import org.springframework.aop.support.AopUtils;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.DefaultApplicationArguments;
import org.springframework.context.ApplicationListener;
import org.springframework.context.annotation.ClassPathScanningCandidateComponentProvider;
import org.springframework.context.event.ContextRefreshedEvent;
import org.springframework.core.env.MapPropertySource;
import org.springframework.core.env.StandardEnvironment;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;
import org.springframework.jdbc.datasource.DriverManagerDataSource;

import javax.sql.DataSource;
import java.lang.reflect.Proxy;
import java.sql.Connection;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.atomic.AtomicBoolean;

import static org.junit.jupiter.api.Assertions.*;

class GeoImportApplicationTest {

    @Test
    void independentApplicationStartsWithoutBusinessCredentialsAndRequiresConfirmation() {
        SpringApplication application = GeoImportApplication.createApplication();
        StandardEnvironment environment = new StandardEnvironment();
        // Explicitly exclude developer credentials, configuration and JVM properties.
        environment.getPropertySources().remove(StandardEnvironment.SYSTEM_ENVIRONMENT_PROPERTY_SOURCE_NAME);
        environment.getPropertySources().remove(StandardEnvironment.SYSTEM_PROPERTIES_PROPERTY_SOURCE_NAME);
        environment.getPropertySources().addFirst(new MapPropertySource("geo-test", Map.of(
                "DB_URL", "jdbc:mysql://127.0.0.1:1/healthpilot_geo_test_db",
                "DB_USERNAME", "unused-test-user",
                "DB_PASSWORD", "unused-test-password"
        )));
        application.setEnvironment(environment);
        AtomicBoolean inspected = new AtomicBoolean();

        application.addListeners((ApplicationListener<ContextRefreshedEvent>) event -> {
            var context = event.getApplicationContext();
            assertNotNull(context.getBean(GeoDatasetLoader.class));
            assertNotNull(context.getBean(GeoImportRepository.class));
            assertNotNull(context.getBean(GeoImportRunner.class));
            assertTrue(AopUtils.isAopProxy(context.getBean(GeoImportService.class)));
            DataSource dataSource = context.getBean(DataSource.class);
            assertSame(dataSource, context.getBean(JdbcTemplate.class).getDataSource());
            assertSame(dataSource, context.getBean(DataSourceTransactionManager.class).getDataSource());
            assertTrue(context.getBeansOfType(JwtService.class).isEmpty());
            assertTrue(context.getBeansOfType(SecurityConfig.class).isEmpty());
            assertTrue(context.getBeansOfType(AgentClient.class).isEmpty());
            assertTrue(context.getBeansOfType(EntityManagerFactory.class).isEmpty());
            assertTrue(context.getBeansOfType(org.flywaydb.core.Flyway.class).isEmpty());
            assertFalse(context.getEnvironment().containsProperty("JWT_SECRET_BASE64"));
            assertEquals("none", context.getEnvironment().getProperty("spring.main.web-application-type"));
            inspected.set(true);
        });

        // The runner must fail before attempting a database connection.
        RuntimeException failure = assertThrows(RuntimeException.class, () -> application.run(
                "--geo-directory=unused", "--geo-database=healthpilot_geo_test_db",
                "--geo-confirm=CANCEL"));
        assertTrue(inspected.get());
        Throwable cause = failure;
        while (cause.getCause() != null) {
            cause = cause.getCause();
        }
        assertInstanceOf(IllegalArgumentException.class, cause);
        assertEquals("未明确确认地理数据导入操作", cause.getMessage());
    }

    @Test
    void businessComponentScanDoesNotDiscoverImportComponents() {
        var scanner = new ClassPathScanningCandidateComponentProvider(true);
        var components = scanner.findCandidateComponents("com.healthpilot.server");
        assertTrue(components.stream().anyMatch(bean ->
                SecurityConfig.class.getName().equals(bean.getBeanClassName())));
        // The test classpath also contains GeoImportModuleTest.TestConfig;
        // check the actual production components, rather than the test fixture.
        Set<String> importComponents = Set.of(GeoImportApplication.class.getName(),
                GeoDatasetLoader.class.getName(), GeoImportRepository.class.getName(),
                GeoImportService.class.getName(), GeoImportRunner.class.getName());
        assertFalse(components.stream().anyMatch(bean ->
                importComponents.contains(bean.getBeanClassName())));
    }

    @Test
    void runnerRejectsUnexpectedDatabaseBeforeLoadingOrImportingData() throws Exception {
        AtomicBoolean closed = new AtomicBoolean();
        Connection connection = (Connection) Proxy.newProxyInstance(
                Connection.class.getClassLoader(), new Class<?>[]{Connection.class},
                (proxy, method, args) -> switch (method.getName()) {
                    case "getCatalog" -> "healthpilot_db";
                    case "close" -> { closed.set(true); yield null; }
                    default -> throw new AssertionError("Unexpected JDBC call: " + method.getName());
                });
        DataSource dataSource = new DriverManagerDataSource() {
            @Override
            public Connection getConnection() {
                return connection;
            }
        };
        StandardEnvironment environment = new StandardEnvironment();
        environment.getPropertySources().addFirst(new MapPropertySource("geo-test-mode",
                Map.of("spring.main.web-application-type", "none")));
        GeoImportRunner runner = new GeoImportRunner(new GeoDatasetLoader(),
                new GeoImportService(new GeoImportRepository(new JdbcTemplate(dataSource))),
                environment, dataSource);

        var failure = assertThrows(IllegalStateException.class, () -> runner.run(new DefaultApplicationArguments(
                "--geo-directory=unused", "--geo-database=healthpilot_geo_test_db",
                "--geo-confirm=IMPORT")));
        assertEquals("目标数据库不一致，预期：healthpilot_geo_test_db，实际：healthpilot_db",
                failure.getMessage());
        assertTrue(closed.get());
    }
}
