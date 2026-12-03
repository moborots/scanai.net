$ErrorActionPreference = "Stop"
Write-Host "Checking Python 3.15..."
py -3.15 --version
if ($LASTEXITCODE -ne 0) { throw "Python 3.15 is not installed or the py launcher cannot find it." }

Write-Host "Checking .NET 10 SDK..."
$sdks = dotnet --list-sdks
$sdks
if (-not ($sdks | Select-String '^10\.')) { throw ".NET 10 SDK is not installed." }

Write-Host "All required runtimes are available."
