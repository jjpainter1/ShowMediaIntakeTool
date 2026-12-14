param(
    [switch]$Quiet
)

$ErrorActionPreference = "SilentlyContinue"
. (Join-Path $PSScriptRoot "packaging-common.ps1")

# Stops the backend this app started (the pid in runtime.json or dev-backend.pid).
# Does not kill whatever happens to be listening on the preferred port.
if (Stop-OwnedBackend -Quiet:$Quiet) {
    exit 0
}
exit 1
