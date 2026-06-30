Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$BackendDir = Resolve-Path (Join-Path $PSScriptRoot "..")
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $VenvPython)) {
    throw "Missing virtualenv Python: $VenvPython. Create it with: python -m venv .venv"
}

$env:PYTHONPATH = "."
$env:PYTHONIOENCODING = "utf-8"

Write-Host "Starting BenchMind Celery worker with:"
Write-Host "  $VenvPython"
Write-Host ""

Set-Location $BackendDir
& $VenvPython -m celery -A app.workers.celery_app worker --pool=solo --concurrency=1 -Q celery --loglevel=info -n benchmind-worker@%h
