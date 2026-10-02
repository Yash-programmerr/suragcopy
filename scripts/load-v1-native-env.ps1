$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$envFile = Join-Path $root '.env.v1.native'
if (-not (Test-Path -LiteralPath $envFile)) {
    throw "Missing V1 environment file: $envFile. Copy .env.v1.native.example and fill in the existing V1 database credentials."
}
foreach ($line in Get-Content -LiteralPath $envFile) {
    if ($line -match '^\s*(#|$)') { continue }
    $parts = $line -split '=', 2
    if ($parts.Count -ne 2 -or -not $parts[0].Trim()) { throw 'Invalid .env.v1.native line' }
    [Environment]::SetEnvironmentVariable($parts[0].Trim(), $parts[1], 'Process')
}
