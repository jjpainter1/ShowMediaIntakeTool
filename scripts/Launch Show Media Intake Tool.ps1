# Daily launcher: backend + Tauri desktop app.
# Never kills a process just because it is listening on the preferred port.

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "packaging-common.ps1")

$Host.UI.RawUI.WindowTitle = "Show Media Intake Tool"
$InstallRoot = Get-InstallRoot
Set-Location $InstallRoot

$setupMarker = Join-Path $InstallRoot ".setup-complete"
if (-not (Test-Path $setupMarker)) {
    Write-Host ""
    Write-Host "WARNING: Setup has not been run. Launching anyway, but if the app fails,"
    Write-Host "run scripts\setup.cmd first."
    Write-Host ""
}

if (-not (Test-RuntimeReady -InstallRoot $InstallRoot) -and -not (Test-DevRuntimeReady -InstallRoot $InstallRoot)) {
    Write-Host ""
    Write-Host "ERROR: Run scripts\setup.cmd first."
    exit 1
}

$mutex = New-Object System.Threading.Mutex($false, "Local\ShowMediaIntakeTool.Launcher")
$mutexOwned = $false
try {
    $mutexOwned = $mutex.WaitOne(10000)
} catch [System.Threading.AbandonedMutexException] {
    $mutexOwned = $true
}
if (-not $mutexOwned) {
    Write-Host "Another launch is already in progress. Try again in a moment."
    exit 1
}

function Show-BackendStartFailure {
    Write-Host ""
    Write-Host "Show Media Intake Tool couldn't start its backend. Details are in backend.log in the install folder."
    Write-Host "Also look in %LOCALAPPDATA%\ShowMediaIntakeTool\logs\smit.log."
    Show-BackendLogTail -InstallRoot $InstallRoot
}

try {
    $appExe = Join-Path $InstallRoot "Show Media Intake Tool.exe"
    if (-not (Test-Path $appExe)) {
        Write-Host ""
        Write-Host "ERROR: Show Media Intake Tool.exe not found in install folder."
        exit 1
    }

    $running = Get-RunningInstance -InstallRoot $InstallRoot
    if ($running) {
        Write-Host "Show Media Intake Tool is already running. Opening the window."
        Start-Process -FilePath $appExe -WorkingDirectory $InstallRoot | Out-Null
        exit 0
    }

    $runtimePath = Get-RuntimeFilePath
    if ($runtimePath -and (Test-Path $runtimePath)) {
        $stale = Read-RuntimeFile
        $livePid = $false
        if ($stale -and $stale.pid) {
            $livePid = $null -ne (Get-Process -Id ([int]$stale.pid) -ErrorAction SilentlyContinue)
        }
        if (-not $livePid) {
            Remove-Item -LiteralPath $runtimePath -Force -ErrorAction SilentlyContinue
        }
    }

    $devPython = Get-DevPythonExecutable -InstallRoot $InstallRoot
    $useDev = $false
    $pythonExe = $null
    if ($devPython -and (Test-DevRuntimeReady -InstallRoot $InstallRoot)) {
        $useDev = $true
        $pythonExe = $devPython
    } else {
        $pythonExe = Get-RuntimePythonExecutable -InstallRoot $InstallRoot
        $env:PYTHONPATH = Get-PythonPackagesDir -InstallRoot $InstallRoot
        $env:PYTHONNOUSERSITE = "1"
    }
    Add-FfmpegToPath -InstallRoot $InstallRoot

    $backend = $null
    if ($useDev) {
        $env:SMIT_AUTH = "off"
        $startBackendScript = Join-Path $InstallRoot "scripts\start-backend.ps1"
        $backend = Start-Process -FilePath "powershell.exe" `
            -ArgumentList "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$startBackendScript`"" `
            -WorkingDirectory $InstallRoot `
            -WindowStyle Hidden `
            -PassThru
    } else {
        Remove-Item Env:SMIT_AUTH -ErrorAction SilentlyContinue
        $backendLog = Join-Path $InstallRoot "backend.log"
        $backend = Start-Process -FilePath $pythonExe `
            -ArgumentList "-m", "backend.serve" `
            -WorkingDirectory $InstallRoot `
            -WindowStyle Hidden `
            -RedirectStandardError $backendLog `
            -PassThru
    }

    if (-not $backend) {
        Show-BackendStartFailure
        exit 1
    }

    Write-Host "Starting backend..."
    $health = Wait-BackendHealth -InstallRoot $InstallRoot -TimeoutSeconds 45
    if (-not $health) {
        if ($useDev) {
            taskkill /F /T /PID $backend.Id 2>$null | Out-Null
        } else {
            Stop-BackendProcess -BackendProcess $backend
            Stop-OwnedBackend -Quiet | Out-Null
        }
        Show-BackendStartFailure
        exit 1
    }

    $endpoint = Get-BackendEndpoint -InstallRoot $InstallRoot
    Write-Host "OK  Backend ready on $endpoint"

    if (-not $health.ffprobe_available) {
        if ($useDev) { taskkill /F /T /PID $backend.Id 2>$null | Out-Null }
        else { Stop-OwnedBackend -Quiet | Out-Null }
        Write-Host ""
        Write-Host "ERROR: ffprobe not found. Re-run scripts\setup.cmd."
        exit 1
    }

    $app = Start-Process -FilePath $appExe -WorkingDirectory $InstallRoot -PassThru
    $app.WaitForExit()

    if ($useDev) {
        taskkill /F /T /PID $backend.Id 2>$null | Out-Null
    } else {
        Stop-OwnedBackend | Out-Null
    }
    exit 0
} finally {
    if ($mutexOwned) {
        $mutex.ReleaseMutex() | Out-Null
        $mutex.Dispose()
    }
}
