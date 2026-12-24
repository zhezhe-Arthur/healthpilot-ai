<#
.SYNOPSIS
    地理区域、用户所在地与内部所在地接口集中验收（17.10）。

.DESCRIPTION
    在 healthpilot_test_db 上集中运行以下测试：
      - GeoDatasetModuleTest            地理数据集静态一致性（不连库）
      - GeoLocationModuleTest           地理区域查询与级联
      - InternalUserLocationTest        用户所在地与内部所在地接口权限
      - InternalSecurityIntegrationTest 内部服务鉴权回归
      - AgentHttpBoundaryTest           委托权限边界回归

    安全约束：
      * 测试库密码通过 SecureString 交互输入，只在当前进程内以环境变量存在，
        结束（含异常）后立即恢复原值，不打印明文、不写入任何文件。
      * 只连接 healthpilot_test_db，测试类内以 SELECT DATABASE() 双重确认。
      * 测试全部在事务内执行并回滚，不写入正式库、不清理正式数据。

.PARAMETER Username
    测试库用户名，默认 healthpilot_app。

.PARAMETER UseMavenWrapper
    强制使用项目内 Maven Wrapper（mvnw.cmd）。

.PARAMETER MavenCommand
    显式指定 Maven 可执行文件路径（如 IntelliJ 自带的 mvn.cmd）。
    省略时依次探测 mvnw.cmd、PATH 中的 mvn、IntelliJ 内置 Maven。

.EXAMPLE
    pwsh -File scripts/test_geo_location_module.ps1

.EXAMPLE
    pwsh -File scripts/test_geo_location_module.ps1 -Username healthpilot_app -UseMavenWrapper
#>

[CmdletBinding()]
param(
    [string]$Username = "healthpilot_app",
    [switch]$UseMavenWrapper,
    [string]$MavenCommand
)

$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$testClasses = @(
    "GeoDatasetModuleTest",
    "GeoLocationModuleTest",
    "InternalUserLocationTest",
    "InternalSecurityIntegrationTest",
    "AgentHttpBoundaryTest"
)
$testFilter = ($testClasses -join ",")
$reportDir = Join-Path $projectRoot "target\surefire-reports"

# 记录原环境变量，结束后原样恢复（Spring 读取 DB_USERNAME / TEST_DB_PASSWORD）。
$touchedVariables = @("DB_USERNAME", "TEST_DB_PASSWORD", "DB_PASSWORD", "HP_TEST_DB_USER", "HP_TEST_DB_PASSWORD")
$previousValues = @{}
foreach ($name in $touchedVariables) {
    $previousValues[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
}

function Resolve-MavenCommand {
    param([string]$Root, [switch]$ForceWrapper)

    if ($MavenCommand) {
        if (-not (Test-Path -LiteralPath $MavenCommand)) {
            throw "未找到指定的 Maven 可执行文件：$MavenCommand"
        }
        return $MavenCommand
    }

    $wrapper = Join-Path $Root "mvnw.cmd"
    if ($ForceWrapper) {
        if (-not (Test-Path -LiteralPath $wrapper)) {
            throw "未找到 Maven Wrapper：$wrapper"
        }
        return $wrapper
    }

    if (Test-Path -LiteralPath $wrapper) {
        return $wrapper
    }

    $maven = Get-Command mvn -ErrorAction SilentlyContinue
    if ($null -ne $maven) {
        return $maven.Source
    }

    # IntelliJ 内置 Maven（本机无独立 Maven 安装，也未生成 Maven Wrapper）。
    # 本机 IntelliJ 安装在 E 盘，先探测已知路径，再按常见目录通配。
    $intellijCandidates = @(
        "E:\Program Files (x86)\IntelliJ IDEA 2026.1\plugins\maven\lib\maven3\bin\mvn.cmd",
        "E:\Program Files (x86)\IntelliJ IDEA*\plugins\maven\lib\maven3\bin\mvn.cmd",
        "E:\Program Files\JetBrains\IntelliJ IDEA*\plugins\maven\lib\maven3\bin\mvn.cmd",
        "${env:ProgramFiles(x86)}\IntelliJ IDEA*\plugins\maven\lib\maven3\bin\mvn.cmd",
        "$env:ProgramFiles\JetBrains\IntelliJ IDEA*\plugins\maven\lib\maven3\bin\mvn.cmd",
        "$env:LOCALAPPDATA\Programs\IntelliJ IDEA*\plugins\maven\lib\maven3\bin\mvn.cmd"
    )

    foreach ($candidate in $intellijCandidates) {
        $found = Get-ChildItem -Path $candidate -ErrorAction SilentlyContinue |
            Sort-Object FullName -Descending |
            Select-Object -First 1
        if ($null -ne $found) {
            return $found.FullName
        }
    }

    throw "未找到 Maven：项目中无 mvnw.cmd，PATH 中没有 mvn，也未探测到 IntelliJ 内置 Maven。请安装 Maven、补充 Maven Wrapper，或通过 -MavenCommand 指定路径后重试。"
}

function Show-SurefireSummary {
    param([string]$Directory, [string[]]$Classes)

    if (-not (Test-Path -LiteralPath $Directory)) {
        Write-Host "未找到 surefire 报告目录，跳过结果汇总：$Directory" -ForegroundColor Yellow
        return
    }

    $total = 0
    $failed = 0
    $skipped = 0
    $rows = @()

    foreach ($class in $Classes) {
        $report = Get-ChildItem -LiteralPath $Directory -Filter "TEST-*$class.xml" -ErrorAction SilentlyContinue |
            Select-Object -First 1

        if ($null -eq $report) {
            $rows += [pscustomobject]@{ 测试类 = $class; 通过 = "-"; 失败 = "-"; 跳过 = "-"; 耗时秒 = "-" }
            continue
        }

        [xml]$xml = Get-Content -LiteralPath $report.FullName -Raw
        $suite = $xml.testsuite

        $tests = [int]$suite.tests
        $errors = [int]$suite.errors
        $failures = [int]$suite.failures
        $ignored = [int]$suite.skipped
        $seconds = [math]::Round([double]$suite.time, 2)

        $total += $tests
        $failed += ($errors + $failures)
        $skipped += $ignored

        $rows += [pscustomobject]@{
            测试类 = $class
            通过   = ($tests - $errors - $failures - $ignored)
            失败   = ($errors + $failures)
            跳过   = $ignored
            耗时秒 = $seconds
        }
    }

    $rows | Format-Table -AutoSize | Out-String | Write-Host

    Write-Host ("汇总：通过 {0}，失败 {1}，跳过 {2}，总计 {3}" -f ($total - $failed - $skipped), $failed, $skipped, $total)

    if ($failed -gt 0) {
        Write-Host "失败用例详见：$Directory" -ForegroundColor Red
    }
}

function Show-ManualCommand {
    param([string]$MavenPath, [string]$TestFilter)

    Write-Host ""
    Write-Host "缺少测试库密码，已停止数据库测试。" -ForegroundColor Yellow
    Write-Host "请由人工在 PowerShell 中设置密码后执行（不要猜测或硬编码密码）：" -ForegroundColor Yellow
    Write-Host ""
    Write-Host "  `$env:DB_USERNAME = 'healthpilot_app'"
    Write-Host "  `$env:TEST_DB_PASSWORD = '<测试库密码>'"
    Write-Host "  Set-Location D:\AI\healthpilot-ai\healthpilot-server"
    Write-Host "  & '$MavenPath' '-Dtest=$TestFilter' '-DfailIfNoTests=true' test"
    Write-Host ""
}

try {
    $mavenCommand = Resolve-MavenCommand -Root $projectRoot -ForceWrapper:$UseMavenWrapper
    Write-Host "Maven：$mavenCommand"

    $securePassword = Read-Host -Prompt "请输入 healthpilot_test_db 的密码（输入不显示）" -AsSecureString

    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($securePassword)
    try {
        $plainPassword = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
    }
    finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
    }

    if ([string]::IsNullOrWhiteSpace($plainPassword)) {
        Show-ManualCommand -MavenPath $mavenCommand -TestFilter $testFilter
        exit 2
    }

    [Environment]::SetEnvironmentVariable("DB_USERNAME", $Username, "Process")
    [Environment]::SetEnvironmentVariable("TEST_DB_PASSWORD", $plainPassword, "Process")
    [Environment]::SetEnvironmentVariable("DB_PASSWORD", $plainPassword, "Process")
    # 兼容历史脚本使用的变量名。
    [Environment]::SetEnvironmentVariable("HP_TEST_DB_USER", $Username, "Process")
    [Environment]::SetEnvironmentVariable("HP_TEST_DB_PASSWORD", $plainPassword, "Process")
    $plainPassword = $null

    Write-Host "测试库：healthpilot_test_db，用户：$Username"
    Write-Host "测试范围：$testFilter"
    Write-Host ""

    Push-Location -LiteralPath $projectRoot
    try {
        & $mavenCommand "-Dtest=$testFilter" "-DfailIfNoTests=true" test
        $exitCode = $LASTEXITCODE
    }
    finally {
        Pop-Location
    }

    Write-Host ""
    Show-SurefireSummary -Directory $reportDir -Classes $testClasses

    if ($exitCode -ne 0) {
        Write-Host "Maven 退出码：$exitCode（存在失败用例或编译错误）" -ForegroundColor Red
        exit $exitCode
    }

    Write-Host "地理区域与所在地模块集中测试通过。" -ForegroundColor Green
}
finally {
    foreach ($name in $touchedVariables) {
        [Environment]::SetEnvironmentVariable($name, $previousValues[$name], "Process")
    }
}
