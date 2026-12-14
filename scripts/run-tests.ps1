# Run manual dev test scripts (filename parser, intake routing).
param(
    [string]$Python = ""
)

$ErrorActionPreference = "Stop"
$Root = Split-Path $PSScriptRoot -Parent
Set-Location $Root

# Default stays the repo venv. -Python or SMIT_PYTHON covers a git worktree
# whose .venv lives in the main checkout.
if (-not $Python) {
    $Python = $env:SMIT_PYTHON
}
if (-not $Python) {
    $Python = Join-Path $Root ".venv\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $Python)) {
        Write-Host "ERROR: .venv not found. Run scripts\setup-dev.cmd first."
        exit 1
    }
} elseif (-not (Test-Path -LiteralPath $Python)) {
    Write-Host "ERROR: Python not found at $Python"
    exit 1
}

$python = $Python

$tests = @(
    "scripts\test_filename_parser.py",
    "scripts\test_intake_routing.py",
    "scripts\test_media_intake.py",
    "scripts\test_config_resilience.py",
    "scripts\test_spec_generator.py",
    "scripts\test_intake_safety.py",
    "scripts\test_runtime_discovery.py",
    "scripts\test_api_phase12.py",
    "scripts\test_cli_noninteractive.py",
    "scripts\test_media_validation.py"
)

$failures = 0
foreach ($test in $tests) {
    Write-Host ""
    Write-Host "=== $test ==="
    & $python $test
    if ($LASTEXITCODE -ne 0) { $failures++ }
}

Write-Host ""
if ($failures -eq 0) {
    Write-Host "All dev tests passed."
    exit 0
}

Write-Host "$failures test script(s) failed."
exit 1
