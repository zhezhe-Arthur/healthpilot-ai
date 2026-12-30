[CmdletBinding()]
param(
    [switch]$MySql,
    [string]$Username = 'healthpilot_test_runner',
    [ValidateRange(1, 65535)]
    [int]$Port = 3306
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Project virtual environment is missing.'
}
$names = 'DEEPSEEK_API_KEY', 'HITL_TEST_MYSQL_USER', 'HITL_TEST_MYSQL_PASSWORD', 'HITL_TEST_MYSQL_PORT'
$previous = @{}
foreach ($name in $names) {
    $previous[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}
$password = $null
Push-Location -LiteralPath $root
try {
    $env:DEEPSEEK_API_KEY = 'offline-hitl-test'
    if ($MySql) {
        $password = Read-Host "Password for $Username on healthpilot_agent_test" -AsSecureString
        if ($password.Length -eq 0) { throw 'Test database password is required.' }
        $env:HITL_TEST_MYSQL_USER = $Username
        $env:HITL_TEST_MYSQL_PASSWORD = [Net.NetworkCredential]::new('', $password).Password
        $env:HITL_TEST_MYSQL_PORT = [string]$Port
    }
    $markers = if ($MySql) { 'not live and not redis' } else { 'not live and not redis and not mysql_hitl' }
    $report = Join-Path $root '.pytest_cache\hitl-acceptance.xml'
    & $python -m pytest -m $markers --tb=short -ra "--junitxml=$report" `
        tests/memory/test_memory_approval_module.py `
        tests/memory/test_long_term_memory_module.py `
        tests/api tests/infrastructure/test_lifespan.py `
        tests/planning/test_plan_contract.py tests/runtime/test_plan_generation.py `
        tests/runtime/test_plan_adjustment.py tests/guardrails/test_safety_middleware.py
    $result = $LASTEXITCODE
    Write-Host "Test report: $report"
} finally {
    if ($null -ne $password) { $password.Dispose() }
    foreach ($name in $names) {
        [Environment]::SetEnvironmentVariable($name, $previous[$name], 'Process')
    }
    Pop-Location
}
exit $result
