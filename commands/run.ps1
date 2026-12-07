# Starts FretLab:  .\commands\run.ps1  (from the project root; works from anywhere)
# Runs the app with the project's virtual environment, from src/ (as `python -m gui.main` there).
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Error "No virtual environment at .venv (expected $python)."
}
Push-Location (Join-Path $root "src")
try {
    & $python -m gui.main @args
} finally {
    Pop-Location  # back to where you started, also after Ctrl+C
}
