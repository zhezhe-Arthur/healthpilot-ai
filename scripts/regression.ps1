<#
.SYNOPSIS
    HealthPilot AI 一键回归测试工具（17.10.1）。

.DESCRIPTION
    串行执行选定范围的回归测试，聚合退出码并输出报告。

    支持范围：
      Python       —— Python 全量离线回归（pytest -m "not live"）
      Environment  —— 环境感知专项（环境模块 + 所在地/计划环境集成）
      Java         —— Java 编译 + 无库单测（GeoDatasetModuleTest、AgentPlanContractTest）
      Database     —— 数据库集成（委托 test_geo_location_module.ps1，SecureString 交互输入密码）

    安全约束：
      * 全程排除 live 标记，不调用真实模型 / QWeather / Tavily。
      * 不读取、打印或持久化数据库密码（Database 范围由子脚本 SecureString 处理）。
      * 任一范围失败返回非零退出码；报告写入 .regression（已加入 .gitignore）。

.PARAMETER Python / Java / Environment / Database
    选择执行范围；全部省略时默认 Python + Java（不含数据库）。

.PARAMETER ReportDir
    报告输出目录，默认 <仓库根>\.regression。

.EXAMPLE
    pwsh -File scripts\regression.ps1

.EXAMPLE
    pwsh -File scripts\regression.ps1 -Environment

.EXAMPLE
    pwsh -File scripts\regression.ps1 -Python -Java -Database
#>

[CmdletBinding()]
param(
    [switch]$Python,
    [switch]$Java,
    [switch]$Environment,
    [switch]$Database,
    [string]$ReportDir
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$agentRoot = Join-Path $repoRoot "healthpilot-agent"
$serverRoot = Join-Path $repoRoot "healthpilot-server"
$pythonExe = Join-Path $agentRoot ".venv\Scripts\python.exe"

if ([string]::IsNullOrWhiteSpace($ReportDir)) {
    $ReportDir = Join-Path $repoRoot ".regression"
}
New-Item -ItemType Directory -Path $ReportDir -Force | Out-Null

$pythonJunitXml = Join-Path $ReportDir "python.xml"
$environmentJunitXml = Join-Path $ReportDir "environment.xml"

# 默认范围：Python + Java（不含数据库）
if (-not ($Python -or $Java -or $Environment -or $Database)) {
    $Python = $true
    $Java = $true
}

# 校验 Python 解释器（Python / Environment 范围需要）
if (($Python -or $Environment) -and -not (Test-Path -LiteralPath $pythonExe)) {
    throw "未找到 Python 虚拟环境：$pythonExe。请先在 healthpilot-agent 创建 .venv。"
}

# 解析 Maven 可执行文件（Java / Database 范围需要）
function Resolve-MavenCommand {
    param([string]$Root, [switch]$ForceWrapper)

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

    throw "未找到 Maven：项目中无 mvnw.cmd，PATH 中没有 mvn，也未探测到 IntelliJ 内置 Maven。请安装 Maven、补充 Maven Wrapper 后重试。"
}

$results = [System.Collections.Generic.List[object]]::new()

function Invoke-Scope {
    param([string]$Name, [scriptblock]$Body)

    Write-Host ""
    Write-Host ("========== {0} ==========" -f $Name) -ForegroundColor Cyan

    $stopwatch = [System.Diagnostics.Stopwatch]::StartNew()
    $exitCode = 1

    try {
        & $Body
        $exitCode = $LASTEXITCODE
    } catch {
        $exitCode = 1
        Write-Host ("{0} 执行异常：{1}" -f $Name, $_.Exception.Message) -ForegroundColor Red
    }

    $stopwatch.Stop()

    $results.Add([pscustomobject]@{
        Name     = $Name
        Status   = if ($exitCode -eq 0) { "PASS" } else { "FAIL" }
        ExitCode = $exitCode
        Seconds  = [math]::Round($stopwatch.Elapsed.TotalSeconds, 2)
    })

    return $exitCode
}

# 需要 Maven 时统一解析一次
$mavenCommand = $null
if ($Java -or $Database) {
    $mavenCommand = Resolve-MavenCommand -Root $serverRoot
    Write-Host "Maven：$mavenCommand"
}

# 1. 环境感知专项（Environment）
if ($Environment) {
    Invoke-Scope "Environment" {
        Push-Location $agentRoot
        try {
            & $pythonExe -m pytest `
                tests/infrastructure/test_environment_module.py `
                tests/infrastructure/test_environment_integration.py `
                -m "not live" -q --tb=short `
                --continue-on-collection-errors `
                --junitxml $environmentJunitXml
        } finally {
            Pop-Location
        }
    } | Out-Null
}

# 2. Python 全量离线回归（Python）
if ($Python) {
    Invoke-Scope "Python" {
        Push-Location $agentRoot
        try {
            & $pythonExe -m pytest `
                tests `
                -m "not live" -q --tb=short `
                --continue-on-collection-errors `
                --junitxml $pythonJunitXml
        } finally {
            Pop-Location
        }
    } | Out-Null
}

# 3. Java 编译 + 无库单测（Java）
if ($Java) {
    Invoke-Scope "Java" {
        Push-Location $serverRoot
        try {
            & $mavenCommand "-o" `
                "-Dtest=GeoDatasetModuleTest,AgentPlanContractTest" `
                "-DfailIfNoTests=true" `
                test
        } finally {
            Pop-Location
        }
    } | Out-Null
}

# 4. 数据库集成（Database，可选，需测试库密码）
if ($Database) {
    Invoke-Scope "Database" {
        $dbScript = Join-Path $serverRoot "scripts\test_geo_location_module.ps1"
        & $dbScript -MavenCommand $mavenCommand
    } | Out-Null
}

# 汇总
Write-Host ""
Write-Host "========== 回归汇总 ==========" -ForegroundColor Cyan
$results | Format-Table -AutoSize | Out-String | Write-Host

$failed = @($results | Where-Object { $_.ExitCode -ne 0 }).Count

$summaryPath = Join-Path $ReportDir "summary.txt"
$summaryLines = @(
    "HealthPilot AI 回归报告  " + (Get-Date -Format "yyyy-MM-dd HH:mm:ss"),
    "报告目录：$ReportDir",
    ""
)
foreach ($row in $results) {
    $summaryLines += ("{0,-12} {1}  (exit {2}, {3}s)" -f $row.Name, $row.Status, $row.ExitCode, $row.Seconds)
}
$summaryLines += @(
    "",
    "总计 $($results.Count) 项，失败 $failed 项。"
)
$summaryLines | Out-File -LiteralPath $summaryPath -Encoding UTF8

if ($failed -gt 0) {
    Write-Host "存在失败范围，汇总与 JUnit/surefire 报告详见：$ReportDir" -ForegroundColor Red
    exit 1
}

Write-Host "全部通过。汇总与报告详见：$ReportDir" -ForegroundColor Green
exit 0
