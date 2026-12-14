# Smoke test for a staged or installed release folder.
# Usage: .\scripts\smoke-test-release.ps1 [install_root]

param(
    [string]$InstallRoot = ""
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "packaging-common.ps1")

if (-not $InstallRoot) {
    $InstallRoot = Get-InstallRoot
}
Set-Location $InstallRoot

$failures = 0

function Assert-Check {
    param(
        [string]$Name,
        [bool]$Condition
    )
    if ($Condition) {
        Write-Host "PASS  $Name"
    } else {
        Write-Host "FAIL  $Name"
        $script:failures++
    }
}

Write-Host ""
Write-Host "======================================================================"
Write-Host "  RELEASE SMOKE TEST"
Write-Host "  $InstallRoot"
Write-Host "======================================================================"
Write-Host ""

Assert-Check "Install integrity" ((Test-InstallIntegrity -InstallRoot $InstallRoot).Count -eq 0)
Assert-Check "setup-complete marker" (Test-Path (Join-Path $InstallRoot ".setup-complete"))
Assert-Check "python-home.txt" (Test-Path (Join-Path $InstallRoot "python-home.txt"))
Assert-Check "No .venv python copy" (-not (Test-Path (Join-Path $InstallRoot ".venv\Scripts\python.exe")))
Assert-Check "python-packages folder" (Test-Path (Get-PythonPackagesDir -InstallRoot $InstallRoot))
Assert-Check "Runtime imports (fastapi, docx)" (Test-RuntimeReady -InstallRoot $InstallRoot)
Assert-Check "Bundled ffprobe" (Test-FfprobeBundled -InstallRoot $InstallRoot)
Assert-Check "Tauri desktop exe" (Test-Path (Join-Path $InstallRoot "Show Media Intake Tool.exe"))

$pythonExe = Get-RuntimePythonExecutable -InstallRoot $InstallRoot
Write-Host "INFO  Python runtime: $pythonExe"

& (Join-Path $InstallRoot "scripts\stop-backend.ps1") | Out-Null
$env:PYTHONPATH = Get-PythonPackagesDir -InstallRoot $InstallRoot
$env:PYTHONNOUSERSITE = "1"
Add-FfmpegToPath -InstallRoot $InstallRoot

$backend = Start-Process -FilePath $pythonExe `
    -ArgumentList "-m", "backend.serve" `
    -WorkingDirectory $InstallRoot `
    -WindowStyle Hidden `
    -PassThru

$health = Wait-BackendHealth -InstallRoot $InstallRoot -TimeoutSeconds 30
$runtimePath = Join-Path $env:LOCALAPPDATA "ShowMediaIntakeTool\runtime.json"
$runtime = $null
if (Test-Path $runtimePath) {
    $runtime = Get-Content -LiteralPath $runtimePath -Raw | ConvertFrom-Json
}

Assert-Check "Backend /api/health reachable" ($null -ne $health)
if ($health) {
    Assert-Check "Health status is ok" ($health.status -eq "ok")
    Assert-Check "Health names this app" ($health.app -eq "ShowMediaIntakeTool")
    Assert-Check "ffprobe_available true" ($health.ffprobe_available -eq $true)
    Assert-Check "API phase 6" ($health.phase -eq 6)
    Assert-Check "spec_generator feature" ($health.api_features -contains "spec_generator")
}
Assert-Check "runtime.json written" ($null -ne $runtime -and $runtime.token -and $runtime.port)

if ($runtime) {
    $base = "http://127.0.0.1:$($runtime.port)"
    $denied = $false
    try {
        Invoke-WebRequest -Uri "$base/api/recent-shows" -UseBasicParsing -TimeoutSec 5 | Out-Null
    } catch {
        $denied = $_.Exception.Response.StatusCode.value__ -eq 401
    }
    Assert-Check "API rejects a missing token" $denied

    $accepted = $false
    try {
        $response = Invoke-WebRequest -Uri "$base/api/recent-shows" -Headers @{ "X-SMIT-Token" = "$($runtime.token)" } -UseBasicParsing -TimeoutSec 5
        $accepted = $response.StatusCode -eq 200
    } catch {
        $accepted = $false
    }
    Assert-Check "API accepts the launch token" $accepted

    $other = Start-Process -FilePath $pythonExe `
        -ArgumentList "-m", "backend.serve" `
        -WorkingDirectory $InstallRoot `
        -WindowStyle Hidden `
        -PassThru
    if ($other.WaitForExit(15000)) {
        Assert-Check "Second backend exits 3" ($other.ExitCode -eq 3)
    } else {
        Stop-BackendProcess -BackendProcess $other
        Assert-Check "Second backend exits 3" $false
    }
}

Stop-BackendProcess -BackendProcess $backend
& (Join-Path $InstallRoot "scripts\stop-backend.ps1") | Out-Null

Write-Host ""
if ($failures -eq 0) {
    Write-Host "SMOKE TEST PASSED - release looks ready to ship."
    exit 0
}

Write-Host "SMOKE TEST FAILED - $failures check(s) failed."
exit 1
