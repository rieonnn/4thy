param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('service1', 'service2', 'service3')]
    [string]$Label,
    [ValidateSet('memory', 'postgres')]
    [string]$CounterBackend = 'memory',
    [switch]$EnableJobs
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $Python)) { $Python = (Get-Command python).Source }
$LogDir = Join-Path $Root 'logs'
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

$Instances = @{
    service1 = @{ instance = 'instance-1'; port = '5001' }
    service2 = @{ instance = 'instance-2'; port = '5002' }
    service3 = @{ instance = 'instance-3'; port = '5003' }
}
$Config = $Instances[$Label]

$env:INSTANCE_ID = $Config.instance
$env:PORT = $Config.port
$env:COUNTER_BACKEND = $CounterBackend
$env:ENABLE_JOBS = if ($EnableJobs) { 'true' } else { 'false' }
if ($CounterBackend -eq 'postgres' -and -not $env:DATABASE_URL) {
    $env:DATABASE_URL = 'postgresql://scaling_user:scaling_pass@localhost:5432/scaling_db'
}

$stdout = Join-Path $LogDir "$Label.out.log"
$stderr = Join-Path $LogDir "$Label.err.log"
$p = Start-Process -FilePath $Python -ArgumentList @('-m', 'service.app') -WorkingDirectory $Root `
    -RedirectStandardOutput $stdout -RedirectStandardError $stderr -PassThru

$PidFile = Join-Path $PSScriptRoot 'local_pids.json'
$Processes = @()
if (Test-Path $PidFile) { $Processes = @(Get-Content $PidFile -Raw | ConvertFrom-Json) }
$Processes += [pscustomobject]@{ label = $Label; pid = $p.Id }
$Processes | ConvertTo-Json | Set-Content -Encoding UTF8 $PidFile
Write-Host "$Label started as $($Config.instance) on port $($Config.port) (PID $($p.Id))"
