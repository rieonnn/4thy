param(
    [ValidateSet('memory', 'postgres')] [string]$CounterBackend = 'memory',
    [switch]$EnableJobs
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $Python)) { $Python = (Get-Command python).Source }
$LogDir = Join-Path $Root 'logs'
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$PidFile = Join-Path $PSScriptRoot 'local_pids.json'
$Processes = @()

function Start-LabProcess([string]$Label, [string[]]$Arguments) {
    $stdout = Join-Path $LogDir "$Label.out.log"
    $stderr = Join-Path $LogDir "$Label.err.log"
    $p = Start-Process -FilePath $Python -ArgumentList $Arguments -WorkingDirectory $Root `
        -RedirectStandardOutput $stdout -RedirectStandardError $stderr -PassThru
    $script:Processes += [pscustomobject]@{ label = $Label; pid = $p.Id }
    Write-Host "$Label started (PID $($p.Id))"
}

$env:COUNTER_BACKEND = $CounterBackend
$env:ENABLE_JOBS = if ($EnableJobs) { 'true' } else { 'false' }
if ($CounterBackend -eq 'postgres' -and -not $env:DATABASE_URL) {
    $env:DATABASE_URL = 'postgresql://scaling_user:scaling_pass@localhost:5432/scaling_db'
}
$env:INSTANCE_ID = 'instance-1'; $env:PORT = '5001'; Start-LabProcess 'service1' @('-m','service.app')
$env:INSTANCE_ID = 'instance-2'; $env:PORT = '5002'; Start-LabProcess 'service2' @('-m','service.app')
$env:INSTANCE_ID = 'instance-3'; $env:PORT = '5003'; Start-LabProcess 'service3' @('-m','service.app')
$env:INSTANCE_URLS = 'http://127.0.0.1:5001,http://127.0.0.1:5002,http://127.0.0.1:5003'
$env:LB_PORT = '8000'; $env:HEALTH_INTERVAL = '5'
Start-LabProcess 'load-balancer' @('-m','load_balancer.app')
$Processes | ConvertTo-Json | Set-Content -Encoding UTF8 $PidFile
Write-Host ''
Write-Host 'Local lab is running. Open http://127.0.0.1:8000/instances'
Write-Host 'Logs are in the logs folder. Stop everything with scripts/stop_local.ps1.'
