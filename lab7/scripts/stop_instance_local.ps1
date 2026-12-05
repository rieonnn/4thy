param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('service1', 'service2', 'service3')]
    [string]$Label
)

$ErrorActionPreference = 'Stop'
$PidFile = Join-Path $PSScriptRoot 'local_pids.json'
if (-not (Test-Path $PidFile)) { throw 'PID file not found. Start the local lab first.' }
$Processes = @(Get-Content $PidFile -Raw | ConvertFrom-Json)
$Target = $Processes | Where-Object { $_.label -eq $Label } | Select-Object -First 1
if (-not $Target) { throw "No recorded process named $Label." }
Stop-Process -Id ([int]$Target.pid) -Force
$Remaining = @($Processes | Where-Object { $_.label -ne $Label })
$Remaining | ConvertTo-Json | Set-Content -Encoding UTF8 $PidFile
Write-Host "$Label stopped (PID $($Target.pid))"
