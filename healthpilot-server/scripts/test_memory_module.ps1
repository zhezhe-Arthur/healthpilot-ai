[CmdletBinding()]
param(
    [ValidateNotNullOrEmpty()]
    [string]$Username = 'healthpilot_test_runner',
    [string]$MavenCommand
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if ($MavenCommand) {
    $MavenCommand = (Resolve-Path -LiteralPath $MavenCommand).Path
} else {
    $wrapper = Join-Path $root 'mvnw.cmd'
    $maven = Get-Command mvn.cmd, mvn -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1
    $ideaMaven = 'E:\Program Files (x86)\IntelliJ IDEA 2026.1\plugins\maven\lib\maven3\bin\mvn.cmd'
    if (Test-Path -LiteralPath $wrapper -PathType Leaf) {
        $MavenCommand = $wrapper
    } elseif ($null -ne $maven) {
        $MavenCommand = $maven.Source
    } elseif (Test-Path -LiteralPath $ideaMaven -PathType Leaf) {
        $MavenCommand = $ideaMaven
    } else {
        throw 'Maven not found. Supply -MavenCommand with the path to mvn.cmd.'
    }
}

$names = 'DB_USERNAME', 'TEST_DB_PASSWORD', 'SPRING_FLYWAY_URL', 'SPRING_FLYWAY_USER', 'SPRING_FLYWAY_PASSWORD'
$previous = @{}
foreach ($name in $names) {
    $previous[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}
$password = Read-Host "Password for $Username on healthpilot_test_db" -AsSecureString
$bstr = [IntPtr]::Zero
Push-Location -LiteralPath $root
try {
    if ($password.Length -eq 0) {
        throw 'Test database password is required.'
    }
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($password)
    $env:TEST_DB_PASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
    $bstr = [IntPtr]::Zero
    $env:DB_USERNAME = $Username
    $env:SPRING_FLYWAY_URL = 'jdbc:mysql://127.0.0.1:3306/healthpilot_test_db'
    $env:SPRING_FLYWAY_USER = $Username
    $env:SPRING_FLYWAY_PASSWORD = $env:TEST_DB_PASSWORD
    & $MavenCommand '-Dtest=UserMemoryModuleTest,AgentHttpBoundaryTest,DecisionModuleTest' `
        '-DfailIfNoTests=true' '-DskipTests=false' '-Dmaven.test.skip=false' test
    $result = $LASTEXITCODE
} finally {
    if ($bstr -ne [IntPtr]::Zero) {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
    }
    $password.Dispose()
    foreach ($name in $names) {
        [Environment]::SetEnvironmentVariable($name, $previous[$name], 'Process')
    }
    Pop-Location
}
exit $result
