# Start the FastAPI backend (dev .venv or production python-packages layout).

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "packaging-common.ps1")

$InstallRoot = Get-InstallRoot
Set-Location $InstallRoot
$backendPort = Get-BackendPort -InstallRoot $InstallRoot
$backendUrl = Get-BackendBaseUrl -InstallRoot $InstallRoot

$devPython = Get-DevPythonExecutable -InstallRoot $InstallRoot
$useDev = $false
$pythonExe = $null

if ($devPython -and (Test-DevRuntimeReady -InstallRoot $InstallRoot)) {
    $useDev = $true
    $pythonExe = $devPython
} elseif (Test-RuntimeReady -InstallRoot $InstallRoot) {
    $pythonExe = Get-RuntimePythonExecutable -InstallRoot $InstallRoot
    $packagesDir = Get-PythonPackagesDir -InstallRoot $InstallRoot
    $env:PYTHONPATH = $packagesDir
    $env:PYTHONNOUSERSITE = "1"
} else {
    Write-Host ""
    Write-Host "Python backend is not ready."
    Write-Host ""
    if ($devPython) {
        Write-Host "Dev .venv found but dependencies are missing. Run:"
        Write-Host "  scripts\setup-dev.cmd"
    } else {
        Write-Host "For local development from source, run:"
        Write-Host "  scripts\setup-dev.cmd"
        Write-Host ""
        Write-Host "For a packaged install (extracted zip), run:"
        Write-Host "  scripts\setup.cmd"
    }
    Write-Host ""
    exit 1
}

Add-FfmpegToPath -InstallRoot $InstallRoot

if ($useDev) {
    Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
    Remove-Item Env:PYTHONNOUSERSITE -ErrorAction SilentlyContinue
    $env:SMIT_AUTH = "off"
    $Host.UI.RawUI.WindowTitle = "Show Media Intake - Backend (dev)"
    Write-Host "Starting backend (dev, auth off) on $backendUrl ..."
    Write-Host "Press Ctrl+C to stop."
    $ErrorActionPreference = "Continue"
    $dataDir = Get-SmitDataDir
    $pidFile = Join-Path $dataDir "dev-backend.pid"
    $proc = Start-Process -FilePath $pythonExe `
        -ArgumentList "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", "$backendPort", "--reload" `
        -WorkingDirectory $InstallRoot `
        -PassThru `
        -NoNewWindow
    $serverPid = Resolve-InterpreterPid -LauncherPid $proc.Id
    Set-Content -LiteralPath $pidFile -Value $serverPid -Encoding ascii
    try {
        Wait-Process -Id $serverPid
    } finally {
        $still = Get-Process -Id $serverPid -ErrorAction SilentlyContinue
        if ($still) {
            taskkill /F /T /PID $serverPid 2>$null | Out-Null
        }
        if (-not $proc.HasExited) {
            taskkill /F /T /PID $proc.Id 2>$null | Out-Null
        }
        if (Test-Path $pidFile) {
            $recorded = (Get-Content -LiteralPath $pidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
            if ("$recorded" -eq "$serverPid") {
                Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue
            }
        }
    }
    exit $proc.ExitCode
}

Remove-Item Env:SMIT_AUTH -ErrorAction SilentlyContinue
$logFile = Join-Path $InstallRoot "backend.log"
# Production always authenticates. serve.py chooses a free port and writes runtime.json.
$ErrorActionPreference = "Continue"
& $pythonExe -m backend.serve 2>&1 | Out-File -FilePath $logFile -Encoding UTF8
exit $LASTEXITCODE
