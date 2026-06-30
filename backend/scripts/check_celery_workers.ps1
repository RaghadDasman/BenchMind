Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$BackendDir = Resolve-Path (Join-Path $PSScriptRoot "..")
$ExpectedPython = (Resolve-Path (Join-Path $BackendDir ".venv\Scripts\python.exe")).Path

$workers = Get-CimInstance Win32_Process |
    Where-Object {
        $_.CommandLine -and
        (
            $_.CommandLine -match "-m\s+celery(\s|$)" -or
            $_.CommandLine -match "(^|[\\\s`"'])celery(\.exe)?(\s|`"|$)"
        ) -and
        $_.CommandLine -match "app\.workers\.celery_app"
    } |
    Select-Object ProcessId, ParentProcessId, ExecutablePath, CommandLine

if (-not $workers) {
    Write-Host "No BenchMind Celery workers are running."
    exit 1
}

$bad = @()
$rootWorkers = @()
foreach ($worker in $workers) {
    $status = "OK"
    $isExpectedPython = $worker.ExecutablePath -eq $ExpectedPython
    $parent = $workers | Where-Object { $_.ProcessId -eq $worker.ParentProcessId } | Select-Object -First 1
    $isVenvChild = (-not $isExpectedPython) -and $parent -and ($parent.ExecutablePath -eq $ExpectedPython)

    if ($isVenvChild) {
        $status = "OK_VENV_CHILD"
    } elseif (-not $isExpectedPython) {
        $status = "WRONG_PYTHON"
        $bad += $worker
    } else {
        $rootWorkers += $worker
    }

    Write-Host "[$status] PID=$($worker.ProcessId)"
    Write-Host "  parent: $($worker.ParentProcessId)"
    Write-Host "  exe: $($worker.ExecutablePath)"
    Write-Host "  cmd: $($worker.CommandLine)"
}

if ($bad.Count -gt 0) {
    Write-Host ""
    Write-Host "Stop the wrong worker(s), then start one worker with:"
    Write-Host "  .\scripts\start_celery_worker.ps1"
    exit 2
}

if ($rootWorkers.Count -gt 1) {
    Write-Host ""
    Write-Host "More than one BenchMind worker is running. Keep only one while debugging RAG comparisons."
    exit 3
}

Write-Host "Exactly one BenchMind worker is running from .venv."
