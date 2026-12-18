$ErrorActionPreference = "Stop"

# ============================================
# HealthPilot AI Java Agent 模块集中测试
# ============================================

Write-Host "==================================================" -ForegroundColor Cyan
Write-Host "HealthPilot AI Java Agent Module Test"
Write-Host "==================================================" -ForegroundColor Cyan

# 获取 Java 服务根目录
$serverRoot = Split-Path -Parent $PSScriptRoot

# 备份原有环境变量
$oldUser = $env:HP_TEST_DB_USER
$oldPassword = $env:HP_TEST_DB_PASSWORD

$exitCode = 1

Push-Location $serverRoot

try {

    # ============================================
    # 1. 检查工程环境
    # ============================================

    if (-not (Test-Path ".\pom.xml")) {
        throw "pom.xml not found"
    }

    Write-Host ""
    Write-Host "[PASS] Maven project found" -ForegroundColor Green

    # ============================================
    # 2. 配置测试数据库
    # ============================================

    $env:HP_TEST_DB_USER = "healthpilot_app"

    Write-Host ""
    Write-Host "Database host : 127.0.0.1:3306"
    Write-Host "Database name : healthpilot_test_db"
    Write-Host "Database user : $env:HP_TEST_DB_USER"
    Write-Host "Python Agent  : Mock"
    Write-Host "LLM API       : Disabled"
    Write-Host ""

    # 安全输入数据库密码
    $securePassword = Read-Host `
        "Enter MySQL password" `
        -AsSecureString

    $credential = New-Object `
        System.Management.Automation.PSCredential `
        ($env:HP_TEST_DB_USER, $securePassword)

    $env:HP_TEST_DB_PASSWORD = `
        $credential.GetNetworkCredential().Password

    if ([string]::IsNullOrWhiteSpace($env:HP_TEST_DB_PASSWORD)) {
        throw "Database password cannot be empty"
    }

    Write-Host ""
    Write-Host "[PASS] Test database credentials configured" -ForegroundColor Green

    # ============================================
    # 3. 配置测试范围
    # ============================================

    $testClasses = @(
        "AgentClientTest",
        "AgentControllerTest",
        "AgentHttpBoundaryTest",
        "AgentServiceTest",
        "AgentTransportConfigTest",
        "AgentPersistenceModuleTest"
    )

    $tests = $testClasses -join ","

    Write-Host ""
    Write-Host "Test classes:" -ForegroundColor Cyan

    foreach ($testClass in $testClasses) {
        Write-Host "  - $testClass"
    }

    # ============================================
    # 4. 检查 Maven
    # ============================================

    if (Test-Path ".\mvnw.cmd") {

        $maven = ".\mvnw.cmd"

    } elseif (Get-Command mvn -ErrorAction SilentlyContinue) {

        $maven = "mvn"

    } else {

        throw "Maven not found"
    }

    Write-Host ""
    Write-Host "[PASS] Maven available" -ForegroundColor Green

    # ============================================
    # 5. 执行集中测试
    # ============================================

    Write-Host ""
    Write-Host "=================================================="
    Write-Host "[TEST] Starting Java Agent module tests"
    Write-Host "=================================================="

    & $maven `
        "-Dtest=$tests" `
        "-DfailIfNoTests=true" `
        test

    $exitCode = $LASTEXITCODE

    if ($exitCode -ne 0) {
        throw "Maven test failed. Exit code: $exitCode"
    }

    # ============================================
    # 6. 输出测试结果
    # ============================================

    Write-Host ""
    Write-Host "==================================================" -ForegroundColor Green
    Write-Host "[PASS] Java Agent module tests completed"
    Write-Host "==================================================" -ForegroundColor Green

    Write-Host ""
    Write-Host "Test reports:"
    Write-Host "$serverRoot\target\surefire-reports"

} catch {

    $exitCode = 1

    Write-Host ""
    Write-Host "==================================================" -ForegroundColor Red
    Write-Host "[FAIL] Java Agent module test failed"
    Write-Host "==================================================" -ForegroundColor Red

    Write-Host $_.Exception.Message -ForegroundColor Red

} finally {

    # ============================================
    # 7. 恢复环境变量及清理凭证
    # ============================================

    $env:HP_TEST_DB_USER = $oldUser

    $env:HP_TEST_DB_PASSWORD = $oldPassword

    if ($null -ne $securePassword) {
        $securePassword.Dispose()
    }

    Remove-Variable securePassword `
        -ErrorAction SilentlyContinue

    Remove-Variable credential `
        -ErrorAction SilentlyContinue

    Pop-Location

    Write-Host ""
    Write-Host "[CLEANUP] Temporary credentials cleared" -ForegroundColor Cyan
}

exit $exitCode