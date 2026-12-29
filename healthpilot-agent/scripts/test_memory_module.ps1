[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Project virtual environment is missing.'
}

$previousKey = $env:DEEPSEEK_API_KEY
Push-Location -LiteralPath $root
try {
    $env:DEEPSEEK_API_KEY = 'offline-memory-test'
    & $python -m pytest -m 'not live and not redis' --tb=short -ra `
        tests/memory/test_long_term_memory_module.py `
        tests/planning/test_plan_contract.py `
        tests/runtime/test_plan_generation.py `
        tests/runtime/test_plan_adjustment.py `
        tests/infrastructure/test_environment_module.py `
        tests/infrastructure/test_environment_integration.py `
        tests/guardrails/test_safety_middleware.py
    $result = $LASTEXITCODE
} finally {
    $env:DEEPSEEK_API_KEY = $previousKey
    Pop-Location
}
exit $result
