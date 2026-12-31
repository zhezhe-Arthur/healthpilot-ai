[CmdletBinding()]
param([switch]$Full)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Project virtual environment is missing.'
}

$savedKey = $env:DEEPSEEK_API_KEY
$tests = if ($Full) { 'tests' } else { 'tests/infrastructure/test_reminder_environment.py' }
$name = if ($Full) { 'scheduling-regression.xml' } else { 'scheduling-module.xml' }
$report = Join-Path $root ".pytest_cache\$name"
Push-Location -LiteralPath $root
try {
    $env:DEEPSEEK_API_KEY = 'offline-scheduling-test'
    & $python -m pytest $tests -m 'not live and not redis and not mysql_hitl' --tb=short -ra "--junitxml=$report"
    $result = $LASTEXITCODE
    Write-Host "Test report: $report"
} finally {
    $env:DEEPSEEK_API_KEY = $savedKey
    Pop-Location
}
exit $result
