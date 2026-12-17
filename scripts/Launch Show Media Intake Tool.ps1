# Daily launcher: backend + Tauri desktop app.
# Never kills a process just because it is listening on the preferred port.
#
# The desktop shortcut runs this hidden (via "Launch Show Media Intake Tool.vbs"),
# so there is no console to read. Every step is logged to
# %LOCALAPPDATA%\ShowMediaIntakeTool\launcher.log and every failure shows a
# plain-English message box. Running it from a terminal still prints progress.

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "packaging-common.ps1")

try { $Host.UI.RawUI.WindowTitle = "Show Media Intake Tool" } catch { }
$InstallRoot = Get-InstallRoot
Set-Location $InstallRoot

function Write-LaunchStatus {
    param(
        [string]$Message,
        [ValidateSet("INFO", "WARN", "ERROR")]
        [string]$Level = "INFO"
    )
    Write-Host $Message
    Write-LauncherLog -Level $Level -Message $Message
}

function Stop-Launch {
    # Log the problem, tell the operator in a message box, and exit.
    param(
        [string]$Message,
        [string]$Details = "",
        [ValidateSet("Error", "Warning", "Information")]
        [string]$Icon = "Error",
        [int]$ExitCode = 1
    )
    $level = if ($Icon -eq "Error") { "ERROR" } else { "WARN" }
    Write-Host ""
    Write-LaunchStatus -Level $level -Message $Message
    if ($Details) {
        Write-Host $Details
        Write-LauncherLog -Level $level -Message ("Details:" + [Environment]::NewLine + $Details)
    }
    $logPath = Get-LauncherLogPath
    Show-LauncherMessage -Icon $Icon -Message ($Message + [Environment]::NewLine + [Environment]::NewLine + "Launcher log: $logPath")
    exit $ExitCode
}

Write-LauncherLog -Message "---- Launch requested from $InstallRoot ----"

try {
    $setupMarker = Join-Path $InstallRoot ".setup-complete"
    if (-not (Test-Path $setupMarker)) {
        Write-LaunchStatus -Level "WARN" -Message "Setup has not been run (.setup-complete is missing). Launching anyway; if the app fails, run scripts\setup.cmd first."
    }

    if (-not (Test-RuntimeReady -InstallRoot $InstallRoot) -and -not (Test-DevRuntimeReady -InstallRoot $InstallRoot)) {
        Stop-Launch -Message "Show Media Intake Tool isn't set up on this computer yet. Run scripts\setup.cmd in the install folder, then open the app again."
    }
} catch {
    Stop-Launch -Message "Show Media Intake Tool couldn't check its Python setup. Run scripts\setup.cmd in the install folder, then try again." -Details "$($_.Exception.Message)"
}

$mutex = New-Object System.Threading.Mutex($false, "Local\ShowMediaIntakeTool.Launcher")
$mutexOwned = $false
try {
    $mutexOwned = $mutex.WaitOne(10000)
} catch [System.Threading.AbandonedMutexException] {
    $mutexOwned = $true
}
if (-not $mutexOwned) {
    Stop-Launch -Icon "Information" -Message "Show Media Intake Tool is already starting. Give it a moment; the window will open on its own."
}

function Unlock-LaunchMutex {
    if ($script:mutexOwned) {
        try { $script:mutex.ReleaseMutex() | Out-Null } catch { }
        $script:mutexOwned = $false
    }
}

function Stop-BackendStartFailure {
    param([string]$Reason)
    $backendLog = Join-Path $InstallRoot "backend.log"
    $tail = Get-LogTailText -Path $backendLog -Lines 25
    Show-BackendLogTail -InstallRoot $InstallRoot
    $message = "Show Media Intake Tool couldn't start its backend. $Reason" + [Environment]::NewLine + [Environment]::NewLine +
        "Details are in backend.log in the install folder and in %LOCALAPPDATA%\ShowMediaIntakeTool\logs\smit.log. If this keeps happening, run scripts\setup.cmd again."
    Stop-Launch -Message $message -Details $tail
}

try {
    $appExe = Join-Path $InstallRoot "Show Media Intake Tool.exe"
    if (-not (Test-Path $appExe)) {
        Stop-Launch -Message "Show Media Intake Tool.exe is missing from $InstallRoot. Extract the release zip again, then run scripts\setup.cmd."
    }

    $running = Get-RunningInstance -InstallRoot $InstallRoot
    if ($running) {
        Write-LaunchStatus -Message "Show Media Intake Tool is already running (backend pid $($running.pid)). Opening the window."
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
            Write-LauncherLog -Message "Removing stale runtime.json."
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
    Write-LauncherLog -Message "Python: $pythonExe (dev runtime: $useDev)"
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
        Stop-BackendStartFailure -Reason "The backend process did not start."
    }

    Write-LaunchStatus -Message "Starting backend (pid $($backend.Id))..."
    $health = Wait-BackendHealth -InstallRoot $InstallRoot -TimeoutSeconds 45
    if (-not $health) {
        if ($useDev) {
            taskkill /F /T /PID $backend.Id 2>$null | Out-Null
        } else {
            Stop-BackendProcess -BackendProcess $backend
            Stop-OwnedBackend -Quiet | Out-Null
        }
        Stop-BackendStartFailure -Reason "It did not answer within 45 seconds."
    }

    $endpoint = Get-BackendEndpoint -InstallRoot $InstallRoot
    Write-LaunchStatus -Message "OK  Backend ready on $endpoint"

    if (-not $health.ffprobe_available) {
        if ($useDev) { taskkill /F /T /PID $backend.Id 2>$null | Out-Null }
        else { Stop-OwnedBackend -Quiet | Out-Null }
        Stop-Launch -Message "ffprobe wasn't found, so Show Media Intake Tool can't check media files. Run scripts\setup.cmd again to restore it."
    }

    $app = Start-Process -FilePath $appExe -WorkingDirectory $InstallRoot -PassThru
    Write-LaunchStatus -Message "Opened Show Media Intake Tool (pid $($app.Id))."
    # The app is up. Let a second double-click find the running instance and
    # focus its window instead of waiting on this launch.
    Unlock-LaunchMutex
    $app.WaitForExit()

    Write-LauncherLog -Message "App closed; stopping the backend."
    if ($useDev) {
        taskkill /F /T /PID $backend.Id 2>$null | Out-Null
    } else {
        Stop-OwnedBackend | Out-Null
    }
    Write-LauncherLog -Message "Launcher finished."
    exit 0
} catch {
    $err = $_
    Stop-Launch -Message "Show Media Intake Tool hit an unexpected problem while starting." -Details "$($err.Exception.Message)$([Environment]::NewLine)$($err.ScriptStackTrace)"
} finally {
    Unlock-LaunchMutex
    $mutex.Dispose()
}
