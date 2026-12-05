$ErrorActionPreference = 'Stop'
$PidFile = Join-Path $PSScriptRoot 'local_pids.json'
if (-not (Test-Path $PidFile)) {
    Write-Host 'PID file not found; no recorded local processes to stop.'
    exit 0
}
$Processes = Get-Content $PidFile -Raw | ConvertFrom-Json
foreach ($item in $Processes) {
    try {
        Stop-Process -Id ([int]$item.pid) -Force -ErrorAction Stop
        Write-Host "$($item.label) stopped (PID $($item.pid))"
    } catch {
        Write-Host "$($item.label): process was already stopped"
    }
}
Remove-Item $PidFile -Force
