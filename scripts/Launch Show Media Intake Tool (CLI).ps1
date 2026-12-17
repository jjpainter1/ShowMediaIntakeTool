# CLI launcher for power users (desktop shortcut target).
# Opens in a normal, visible console window. Python is attached directly to
# this console (see Invoke-AppPython), so the menu and prompts show up and the
# window closes with Python's own exit code.

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "packaging-common.ps1")

$InstallRoot = Get-InstallRoot
Set-Location $InstallRoot

if (-not (Test-RuntimeReady -InstallRoot $InstallRoot)) {
    Write-Host "ERROR: Run scripts\setup.cmd first."
    exit 1
}

Add-FfmpegToPath -InstallRoot $InstallRoot
$exitCode = Invoke-AppPython -InstallRoot $InstallRoot (Join-Path $InstallRoot "cli_intake.py")
exit $exitCode
