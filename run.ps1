# One command to start the app. Creates the venv on first run if it is missing.
#
# Usage:  .\run.ps1
#         .\run.ps1 -Test        run the tests instead
#
# The venv's own pip cannot reach PyPI behind a TLS-inspecting proxy, so
# installs go through the system pip with --python. If you are on a normal
# network, plain `.venv\Scripts\pip install -r requirements.txt` works too.

param([switch]$Test)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$venvPython = ".\.venv\Scripts\python.exe"

if (-not (Test-Path $venvPython)) {
    Write-Host "Creating the virtual environment..." -ForegroundColor Cyan
    python -m venv .venv
    Write-Host "Installing dependencies..." -ForegroundColor Cyan
    python -m pip --python $venvPython install -r requirements.txt
}

if (Test-Path ".env") {
    Get-Content .env | ForEach-Object {
        if ($_ -match '^\s*([^#=]+?)\s*=\s*(.*)$') {
            [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2])
        }
    }
    Write-Host "Loaded .env" -ForegroundColor DarkGray
}

if ($Test) {
    & $venvPython -m pytest -q
    exit $LASTEXITCODE
}

if ([string]::IsNullOrWhiteSpace($env:GEMINI_API_KEY) -and [string]::IsNullOrWhiteSpace($env:ANTHROPIC_API_KEY)) {
    Write-Host "No API key - running in STUB mode (the app still works)." -ForegroundColor Yellow
} elseif (-not [string]::IsNullOrWhiteSpace($env:GEMINI_API_KEY)) {
    Write-Host "Live mode: Gemini." -ForegroundColor Green
} else {
    Write-Host "Live mode: Claude." -ForegroundColor Green
}

Write-Host "Open http://localhost:8000" -ForegroundColor Cyan
& $venvPython -m uvicorn app.main:app --reload --port 8000
