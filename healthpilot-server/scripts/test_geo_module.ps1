$ErrorActionPreference = "Stop"

$ServerDirectory = Split-Path -Parent $PSScriptRoot

$OriginalUser = $env:HP_GEO_TEST_DB_USER
$OriginalPassword = $env:HP_GEO_TEST_DB_PASSWORD

$SecurePassword = $null
$PasswordPointer = [IntPtr]::Zero
$LocationChanged = $false
$ExitCode = 1

try {

    $env:HP_GEO_TEST_DB_USER = "healthpilot_geo_test"

    $SecurePassword = Read-Host `
        "Geo test database password" `
        -AsSecureString

    $PasswordPointer =
        [Runtime.InteropServices.Marshal]::SecureStringToBSTR(
            $SecurePassword
        )

    $env:HP_GEO_TEST_DB_PASSWORD =
        [Runtime.InteropServices.Marshal]::PtrToStringBSTR(
            $PasswordPointer
        )

    Push-Location $ServerDirectory
    $LocationChanged = $true

    $MavenWrapper = Join-Path `
        $ServerDirectory `
        "mvnw.cmd"

    if (Test-Path -LiteralPath $MavenWrapper) {

        $MavenCommand = $MavenWrapper

    } else {

        $MavenCommand = (
            Get-Command mvn -ErrorAction Stop
        ).Source
    }

    Write-Host ""
    Write-Host "========================================"
    Write-Host "HealthPilot Geo Module Tests"
    Write-Host "Database: healthpilot_geo_test_db"
    Write-Host "========================================"
    Write-Host ""

    & $MavenCommand `
        "test" `
        "-Dtest=GeoDatasetModuleTest,GeoImportModuleTest,GeoImportApplicationTest"

    $ExitCode = $LASTEXITCODE

    if ($ExitCode -ne 0) {

        throw "Geo module tests failed."
    }

    Write-Host ""
    Write-Host "All geo module tests passed."
    Write-Host ""

} catch {

    $ExitCode = 1

    Write-Host $_.Exception.Message

} finally {

    if ($PasswordPointer -ne [IntPtr]::Zero) {

        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR(
            $PasswordPointer
        )
    }

    if ($null -ne $SecurePassword) {

        $SecurePassword.Dispose()
    }

    [Environment]::SetEnvironmentVariable(
        "HP_GEO_TEST_DB_USER",
        $OriginalUser,
        "Process"
    )

    [Environment]::SetEnvironmentVariable(
        "HP_GEO_TEST_DB_PASSWORD",
        $OriginalPassword,
        "Process"
    )

    if ($LocationChanged) {

        Pop-Location
    }
}

exit $ExitCode
