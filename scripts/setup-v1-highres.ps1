$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$runtime = Join-Path $root '.runtime-v1'
$source = Join-Path $runtime 'mbctd-src'
$venv = Join-Path $runtime 'mbctd-venv'
$python = Join-Path $venv 'Scripts\python.exe'
$modelDir = Join-Path $runtime 'storage\models\mbctd'
$model = Join-Path $modelDir 'model.pth'
$commit = '579bd756d11025c8545145da234cede08feb1825'

New-Item -ItemType Directory -Force $runtime, $modelDir | Out-Null
if (-not (Test-Path -LiteralPath $source)) {
    git clone https://github.com/abdelpy/MBCTD.git $source
    if ($LASTEXITCODE -ne 0) { throw 'Could not download MBCTD source' }
}
$actual = (git -C $source rev-parse HEAD).Trim()
if ($actual -ne $commit) {
    git -C $source fetch origin $commit
    if ($LASTEXITCODE -ne 0) { throw 'Could not fetch pinned MBCTD source' }
    git -C $source checkout --detach $commit
    if ($LASTEXITCODE -ne 0) { throw 'Could not select pinned MBCTD source' }
}
if (-not (Test-Path -LiteralPath $python)) {
    py -3.11 -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.11 is required' }
}
& $python -m pip install --disable-pip-version-check --timeout 120 'gdown==5.2.0'
if ($LASTEXITCODE -ne 0) { throw 'Could not install model downloader' }
& $python -m pip install --disable-pip-version-check --timeout 120 'torch==2.5.1+cpu' 'torchvision==0.20.1+cpu' --index-url https://download.pytorch.org/whl/cpu
if ($LASTEXITCODE -ne 0) { throw 'Could not install isolated PyTorch' }
& $python -m pip install --disable-pip-version-check --timeout 120 'timm==1.0.30' 'opencv-python-headless==4.12.0.88'
if ($LASTEXITCODE -ne 0) { throw 'Could not install isolated model dependencies' }
& $python (Join-Path $PSScriptRoot 'download-v1-mbctd.py') $model
if ($LASTEXITCODE -ne 0) { throw 'Model download did not finish; run this script again to resume' }
$expected = 'b6e53c6c7aced3cf25a4109e4788c48933a160591ea116eb286e992f1e0c8fbb'
$actualHash = (Get-FileHash -LiteralPath $model -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actualHash -ne $expected) { throw 'MBCTD model checksum mismatch' }
Write-Output "V1 high-resolution model ready: $model"
