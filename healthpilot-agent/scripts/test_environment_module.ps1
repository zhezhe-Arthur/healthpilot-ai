<#
.SYNOPSIS
    环境感知模块集中验收（17.10，Python 侧）。

.DESCRIPTION
    使用项目 .venv 运行：
      - tests/infrastructure/test_environment_module.py    环境聚合、缓存、工具与计划环境既有用例
      - tests/infrastructure/test_environment_integration.py  17.10 所在地解析与环境接入集成用例

    默认使用 -m "not live" 排除真实 API 用例，
    不消耗 QWeather、Tavily 与真实模型额度。

.PARAMETER Keyword
    只运行名称匹配的用例，便于定向修复。

.PARAMETER Full
    额外运行完整 Python 测试集（仍排除 live）。

.EXAMPLE
    pwsh -File scripts/test_environment_module.ps1

.EXAMPLE
    pwsh -File scripts/test_environment_module.ps1 -Keyword location
#>

[CmdletBinding()]
param(
    [string]$Keyword,
    [switch]$Full
)

$ErrorActionPreference = "Stop"

$agentRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $agentRoot ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $python)) {
    throw "未找到项目虚拟环境：$python。请先创建 healthpilot-agent/.venv。"
}

$targets = @(
    "tests/infrastructure/test_environment_module.py",
    "tests/infrastructure/test_environment_integration.py"
)

if ($Full) {
    $targets = @("tests")
}

$pytestArgs = @(
    "-m", "not live",
    "-q",
    "--durations=10"
)

if ($Keyword) {
    $pytestArgs += @("-k", $Keyword)
}

$pytestArgs += $targets

Write-Host "Python：$python"
Write-Host "测试范围：$($targets -join ', ')（排除 live 标记）"

if ($Keyword) {
    Write-Host "关键字过滤：$Keyword"
}

Write-Host ""

Push-Location -LiteralPath $agentRoot
try {
    & $python @pytestArgs
    $exitCode = $LASTEXITCODE
}
finally {
    Pop-Location
}

Write-Host ""

if ($exitCode -eq 0) {
    Write-Host "环境感知模块集中测试通过。" -ForegroundColor Green
}
else {
    Write-Host "pytest 退出码：$exitCode" -ForegroundColor Red
    Write-Host "失败详情请查看上方 pytest 输出（-q 模式下会列出失败用例与断言位置）。" -ForegroundColor Yellow
}

exit $exitCode
