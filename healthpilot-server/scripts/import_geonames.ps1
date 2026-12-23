param(
    [string]$Database = "healthpilot_db",

    [string]$DataDirectory = "",

    [string]$DatabaseUser = "healthpilot_app",

    [string]$DatabaseHost = "127.0.0.1",

    [int]$DatabasePort = 3306
)

$ErrorActionPreference = "Stop"

$ServerDirectory = Split-Path -Parent $PSScriptRoot
$ProjectDirectory = Split-Path -Parent $ServerDirectory

if ([string]::IsNullOrWhiteSpace($DataDirectory)) {

    $DataDirectory = Join-Path `
        $ProjectDirectory `
        "data\geonames"
}

$DataDirectory = (
    Resolve-Path -LiteralPath $DataDirectory
).Path

if ($Database -notmatch '^[A-Za-z0-9_]+$') {

    throw "Invalid database name."
}

if ($DatabaseHost -notmatch '^[A-Za-z0-9.-]+$') {

    throw "Invalid database host."
}

if ($DatabasePort -lt 1 -or $DatabasePort -gt 65535) {

    throw "Invalid database port."
}

Write-Host ""
Write-Host "========================================"
Write-Host "HealthPilot Geo Dataset Import"
Write-Host "========================================"
Write-Host "Database host: $DatabaseHost"
Write-Host "Database port: $DatabasePort"
Write-Host "Database name: $Database"
Write-Host "Database user: $DatabaseUser"
Write-Host "Data directory: $DataDirectory"
Write-Host "========================================"
Write-Host ""

$Confirmation = Read-Host `
    "Type IMPORT to confirm"

if ($Confirmation -cne "IMPORT") {

    Write-Host "Import cancelled."
    exit 0
}

# Preserve existing process environment variables.
$EnvironmentNames = @(
    "DB_URL",
    "DB_USERNAME",
    "DB_PASSWORD"
)

$OriginalEnvironment = @{}

foreach ($Name in $EnvironmentNames) {

    $OriginalEnvironment[$Name] =
        [Environment]::GetEnvironmentVariable(
            $Name,
            "Process"
        )
}

$PasswordPointer = [IntPtr]::Zero
$SecurePassword = $null
$LocationChanged = $false
$ExitCode = 1

try {

    $SecurePassword = Read-Host `
        "Database password" `
        -AsSecureString

    $PasswordPointer =
        [Runtime.InteropServices.Marshal]::
        SecureStringToBSTR($SecurePassword)

    $env:DB_PASSWORD =
        [Runtime.InteropServices.Marshal]::
        PtrToStringBSTR($PasswordPointer)

    $env:DB_USERNAME = $DatabaseUser

    $env:DB_URL = `
        "jdbc:mysql://${DatabaseHost}:${DatabasePort}/${Database}?serverTimezone=UTC&characterEncoding=UTF-8"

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

    $RunnerArguments = @(
        "--spring.main.web-application-type=none"
        "--geo-directory=`"$DataDirectory`""
        "--geo-database=$Database"
        "--geo-confirm=IMPORT"
    ) -join " "

    Write-Host ""
    Write-Host "Starting geo dataset import..."
    Write-Host ""

    & $MavenCommand `
        "spring-boot:run" `
        "-Dspring-boot.run.main-class=com.healthpilot.geoimport.GeoImportApplication" `
        "-Dspring-boot.run.arguments=$RunnerArguments"

    $ExitCode = $LASTEXITCODE

    if ($ExitCode -ne 0) {

        throw "Geo dataset import failed. Exit code: $ExitCode"
    }

    Write-Host ""
    Write-Host "Geo dataset import completed."
    Write-Host ""

} catch {

    $ExitCode = 1

    Write-Host ""
    Write-Host $_.Exception.Message
    Write-Host "Import did not complete successfully."

} finally {

    if ($PasswordPointer -ne [IntPtr]::Zero) {

        [Runtime.InteropServices.Marshal]::
        ZeroFreeBSTR($PasswordPointer)
    }

    if ($null -ne $SecurePassword) {

        $SecurePassword.Dispose()
    }

    foreach ($Name in $EnvironmentNames) {

        [Environment]::SetEnvironmentVariable(
            $Name,
            $OriginalEnvironment[$Name],
            "Process"
        )
    }

    if ($LocationChanged) {

        Pop-Location
    }
}

exit $ExitCode
