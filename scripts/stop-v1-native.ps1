$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$stateFile = Join-Path $root '.runtime-v1\processes.json'
function Stop-ProcessTree([int]$processId) {
    $children = Get-CimInstance Win32_Process -Filter "ParentProcessId=$processId" -ErrorAction SilentlyContinue
    foreach ($child in $children) { Stop-ProcessTree $child.ProcessId }
    Stop-Process -Id $processId -ErrorAction SilentlyContinue
}
if (Test-Path $stateFile) {
    $state = Get-Content $stateFile -Raw | ConvertFrom-Json
    foreach ($entry in $state.PSObject.Properties) {
        if ($entry.Name -eq 'wsl-keepalive') { continue }
        $proc = Get-Process -Id $entry.Value.Id -ErrorAction SilentlyContinue
        if ($proc -and $proc.StartTime.ToUniversalTime().ToString('o') -eq ([datetime]$entry.Value.StartTimeUtc).ToUniversalTime().ToString('o')) {
            Stop-ProcessTree $proc.Id
        }
    }
}
wsl -d Ubuntu-24.04 -u root -- systemctl stop redis-server postgresql
if (Test-Path $stateFile) {
    $keepalive = $state.'wsl-keepalive'
    $proc = if ($keepalive) { Get-Process -Id $keepalive.Id -ErrorAction SilentlyContinue } else { $null }
    if ($proc -and $proc.StartTime.ToUniversalTime().ToString('o') -eq ([datetime]$keepalive.StartTimeUtc).ToUniversalTime().ToString('o')) {
        Stop-ProcessTree $proc.Id
    }
    Remove-Item -LiteralPath $stateFile
}
Write-Output 'V1 native processes stopped. Data remains on disk.'
