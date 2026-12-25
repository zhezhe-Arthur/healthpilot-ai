[CmdletBinding()]
param(
    [string]$Username = "healthpilot_app",
    [string]$MavenCommand
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$testClass = "com.healthpilot.server.decision.DecisionJdbcPreflightTest"
$reportPath = Join-Path $projectRoot "target\surefire-reports\TEST-$testClass.xml"
$names = @("DB_USERNAME", "TEST_DB_PASSWORD", "DB_PASSWORD",
           "DB_URL", "HP_TEST_DB_USER", "HP_TEST_DB_PASSWORD")
$previous = @{}
foreach ($name in $names) {
    $previous[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
}

$securePassword = $null
$bstr = [IntPtr]::Zero
$plainPassword = $null
$exitCode = 1
$pushed = $false

function Find-Maven {
    if ($MavenCommand) {
        if (-not (Test-Path -LiteralPath $MavenCommand -PathType Leaf)) {
            throw "Specified Maven executable does not exist: $MavenCommand"
        }
        return (Resolve-Path -LiteralPath $MavenCommand).Path
    }
    $wrapper = Join-Path $projectRoot "mvnw.cmd"
    if (Test-Path -LiteralPath $wrapper -PathType Leaf) {
        return $wrapper
    }
    $command = Get-Command mvn.cmd, mvn -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($null -ne $command) {
        return $command.Source
    }
    $ideaMaven = "E:\Program Files (x86)\IntelliJ IDEA 2026.1\plugins\maven\lib\maven3\bin\mvn.cmd"
    if (Test-Path -LiteralPath $ideaMaven -PathType Leaf) {
        return $ideaMaven
    }
    throw "Maven not found. Use -MavenCommand with the full path to mvn.cmd."
}

try {
    Write-Host "============================================================" -ForegroundColor Cyan
    Write-Host "HealthPilot AI - 18.10 Java Decision Module Test"
    Write-Host "============================================================" -ForegroundColor Cyan

    if (-not (Test-Path -LiteralPath (Join-Path $projectRoot "pom.xml"))) {
        throw "pom.xml not found. Put this script under healthpilot-server\scripts."
    }
    $testPath = Join-Path $projectRoot "src\test\java\com\healthpilot\server\decision\DecisionModuleTest.java"
    if (-not (Test-Path -LiteralPath $testPath -PathType Leaf)) {
        throw "DecisionModuleTest.java not found at: $testPath"
    }
    if ([string]::IsNullOrWhiteSpace($Username)) {
        throw "Test database username must not be empty."
    }
    $maven = Find-Maven

    Write-Host "Maven        : $maven"
    Write-Host "Database     : 127.0.0.1:3306/healthpilot_test_db"
    Write-Host "Username     : $Username"
    Write-Host "Python Agent : MOCK"
    Write-Host "LLM API      : DISABLED"
    Write-Host "Test class   : $testClass"
    Write-Host ""

    $securePassword = Read-Host "Enter test MySQL user password" -AsSecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($securePassword)
    try {
        $plainPassword = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
        $bstr = [IntPtr]::Zero
    }
    if ([string]::IsNullOrWhiteSpace($plainPassword)) {
        throw "Test database password must not be empty."
    }

    # Process-local settings only. Restore all previous values in finally.
    $env:DB_USERNAME = $Username
    $env:TEST_DB_PASSWORD = $plainPassword
    $env:DB_PASSWORD = $plainPassword
    $env:HP_TEST_DB_USER = $Username
    $env:HP_TEST_DB_PASSWORD = $plainPassword
    $env:DB_URL = "jdbc:mysql://127.0.0.1:3306/healthpilot_test_db"
    $plainPassword = $null

    Push-Location -LiteralPath $projectRoot
    $pushed = $true

    # Delete only the old report for this class, so a compile failure
    # can never be mistaken for a previous successful run.
    if (Test-Path -LiteralPath $reportPath) {
        Remove-Item -LiteralPath $reportPath -Force
    }

    Write-Host "[TEST] Running Java decision module..." -ForegroundColor Cyan
    & $maven "-Dtest=$testClass" "-DfailIfNoTests=true" "-DskipTests=false" "-Dmaven.test.skip=false" test
    $mavenExit = $LASTEXITCODE

    if (Test-Path -LiteralPath $reportPath) {
        [xml]$report = Get-Content -LiteralPath $reportPath -Raw
        $suite = $report.testsuite
        $tests = [int]$suite.tests
        $failures = [int]$suite.failures
        $errors = [int]$suite.errors
        $skipped = [int]$suite.skipped
        $passed = $tests - $failures - $errors - $skipped

        Write-Host ""
        Write-Host "=================== Test summary ==================="
        Write-Host "Executed : $tests"
        Write-Host "Passed   : $passed"
        Write-Host "Failures : $failures"
        Write-Host "Errors   : $errors"
        Write-Host "Skipped  : $skipped"
        Write-Host "Report   : $reportPath"

        if ($mavenExit -ne 0 -or $tests -le 0 -or $failures -gt 0 -or $errors -gt 0 -or $skipped -gt 0) {
            throw "Decision module tests did not pass completely. Maven exit code: $mavenExit"
        }
    } else {
        throw "No current Surefire report generated. Check Maven compile/startup errors (exit code: $mavenExit)."
    }

    Write-Host "[PASS] Java decision module tests completed." -ForegroundColor Green
    $exitCode = 0
}
catch {
    Write-Host "[FAIL] $($_.Exception.Message)" -ForegroundColor Red
    $exitCode = 1
}
finally {
    if ($pushed) { Pop-Location }
    if ($bstr -ne [IntPtr]::Zero) {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
    }
    if ($null -ne $securePassword) { $securePassword.Dispose() }
    $plainPassword = $null
    foreach ($name in $names) {
        [Environment]::SetEnvironmentVariable($name, $previous[$name], "Process")
    }
    Write-Host "[CLEANUP] Temporary credential environment restored." -ForegroundColor Cyan
}

exit $exitCode
