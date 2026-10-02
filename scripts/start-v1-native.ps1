$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$runtime = Join-Path $root '.runtime-v1'
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'
$python = Join-Path $backend '.venv-v1\Scripts\python.exe'
$node = (Get-Command node.exe).Source
$envFile = Join-Path $root '.env.v1.native'
if (-not (Test-Path $python)) { throw "Missing V1 Python environment: $python" }
if (-not (Test-Path $envFile)) { throw "Missing V1 environment: $envFile" }
New-Item -ItemType Directory -Force $runtime, (Join-Path $runtime 'storage') | Out-Null
foreach ($line in Get-Content -LiteralPath $envFile) {
    if ($line -match '^\s*(#|$)') { continue }
    $parts = $line -split '=', 2
    [Environment]::SetEnvironmentVariable($parts[0].Trim(), $parts[1], 'Process')
}
$stateFile = Join-Path $runtime 'processes.json'
$state = @{}
if (Test-Path $stateFile) {
    $saved = Get-Content $stateFile -Raw | ConvertFrom-Json
    foreach ($entry in $saved.PSObject.Properties) { $state[$entry.Name] = $entry.Value }
}
$oldKeepalive = $state['wsl-keepalive']
$keepalive = if ($oldKeepalive) { Get-Process -Id $oldKeepalive.Id -ErrorAction SilentlyContinue } else { $null }
if (-not ($keepalive -and $keepalive.StartTime.ToUniversalTime().ToString('o') -eq ([datetime]$oldKeepalive.StartTimeUtc).ToUniversalTime().ToString('o'))) {
    $keepalive = Start-Process -FilePath (Get-Command wsl.exe).Source -ArgumentList @('-d','Ubuntu-24.04','-u','root','--','sleep','infinity') -WindowStyle Hidden -PassThru
    $state['wsl-keepalive'] = @{ Id = $keepalive.Id; StartTimeUtc = $keepalive.StartTime.ToUniversalTime().ToString('o') }
    $state | ConvertTo-Json -Depth 3 | Set-Content -LiteralPath $stateFile -Encoding UTF8
}

wsl -d Ubuntu-24.04 -u root -- systemctl start postgresql redis-server
if ($LASTEXITCODE -ne 0) { throw 'V1 WSL database or Redis failed to start' }
$probe = 'import os,psycopg,redis; c=psycopg.connect(os.environ["DATABASE_SYNC_URL"].replace("postgresql+psycopg://","postgresql://"),connect_timeout=2); c.execute("select 1"); redis.Redis.from_url(os.environ["REDIS_URL"],socket_connect_timeout=2).ping()'
$dependenciesReady = $false
for ($attempt = 0; $attempt -lt 30; $attempt++) {
    & $python -c $probe 2>$null | Out-Null
    if ($LASTEXITCODE -eq 0) { $dependenciesReady = $true; break }
    Start-Sleep -Seconds 2
}
if (-not $dependenciesReady) { throw 'V1 PostgreSQL and Redis are not reachable from Windows' }

$processes = @(
    @{ Name = 'api'; File = $python; Args = @('-m','uvicorn','app.main:app','--host','127.0.0.1','--port','8001'); Cwd = $backend },
    @{ Name = 'worker'; File = $python; Args = @('-m','celery','-A','app.workers.celery_app:celery_app','worker','--loglevel=info','--pool=solo','--queues=cpu','--hostname=v1-cpu@%h'); Cwd = $backend },
    @{ Name = 'ml-worker'; File = $python; Args = @('-m','celery','-A','app.workers.celery_app:celery_app','worker','--loglevel=info','--pool=solo','--queues=ml','--hostname=v1-ml@%h'); Cwd = $backend },
    @{ Name = 'scheduler'; File = $python; Args = @('-m','celery','-A','app.workers.celery_app:celery_app','beat','--loglevel=info','--schedule','../.runtime-v1/celerybeat-schedule'); Cwd = $backend },
    @{ Name = 'frontend'; File = $node; Args = @('node_modules/next/dist/bin/next','start','-p','3001','-H','127.0.0.1'); Cwd = $frontend }
)
foreach ($item in $processes) {
    $old = $state[$item.Name]
    $running = if ($old) { Get-Process -Id $old.Id -ErrorAction SilentlyContinue } else { $null }
    if ($running -and $running.StartTime.ToUniversalTime().ToString('o') -eq ([datetime]$old.StartTimeUtc).ToUniversalTime().ToString('o')) { continue }
    $outLog = Join-Path $runtime "$($item.Name).out.log"
    $errLog = Join-Path $runtime "$($item.Name).err.log"
    Remove-Item -LiteralPath $outLog, $errLog -ErrorAction SilentlyContinue
    $proc = Start-Process -FilePath $item.File -ArgumentList $item.Args -WorkingDirectory $item.Cwd -RedirectStandardOutput $outLog -RedirectStandardError $errLog -WindowStyle Hidden -PassThru
    $state[$item.Name] = @{ Id = $proc.Id; StartTimeUtc = $proc.StartTime.ToUniversalTime().ToString('o') }
}
$state | ConvertTo-Json -Depth 3 | Set-Content -LiteralPath $stateFile -Encoding UTF8
$appReady = $false
for ($attempt = 0; $attempt -lt 30; $attempt++) {
    try {
        $health = Invoke-RestMethod 'http://127.0.0.1:3001/local-api/api/v1/health' -TimeoutSec 2
        if ($health.version -eq '1.0') { $appReady = $true; break }
    } catch { }
    Start-Sleep -Seconds 2
}
if (-not $appReady) { throw "V1 processes launched but the frontend/API did not become ready. Check logs in $runtime" }
Write-Output 'V1 native ready. UI: http://localhost:3001  API: http://localhost:8001/api/v1/health'
