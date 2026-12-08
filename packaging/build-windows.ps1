# Build dist\Jargon-Setup.exe: double-click to install, model included, unsigned.
# Run from PowerShell in the repo:  powershell -ExecutionPolicy Bypass -File packaging\build-windows.ps1
# Needs uv and Inno Setup 6; both are installed for you if missing.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

function Invoke-Native([scriptblock]$command) {
    & $command
    if ($LASTEXITCODE) { throw "Failed ($LASTEXITCODE): $command" }
}

function Find-InnoSetup {
    $candidates = @(
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
    )
    $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
}

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "==> Installing uv"
    powershell -ExecutionPolicy Bypass -c "irm https://astral.sh/uv/install.ps1 | iex"
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
}
$iscc = Find-InnoSetup
if (-not $iscc) {
    Write-Host "==> Installing Inno Setup"
    Invoke-Native { winget install --id JRSoftware.InnoSetup --exact --silent `
        --accept-package-agreements --accept-source-agreements }
    $iscc = Find-InnoSetup
    if (-not $iscc) { throw "Inno Setup installed, but ISCC.exe was not found" }
}

$build = "build\windows"
Remove-Item -Recurse -Force $build, "dist\jargon", "dist\Jargon-Setup.exe" -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $build, "dist" | Out-Null

Write-Host "==> Fetching the model"
$env:JARGON_MODELS_DIR = "$build\models"
Invoke-Native { uv run --frozen jargon download }
$modelDir = (Get-ChildItem -Directory "$build\models" | Select-Object -First 1).FullName
Remove-Item -Recurse -Force "$modelDir\.cache" -ErrorAction SilentlyContinue  # download bookkeeping
Remove-Item Env:\JARGON_MODELS_DIR

Write-Host "==> Freezing the app"
$env:JARGON_MODEL_DIR = $modelDir
Invoke-Native { uv run --frozen --group build pyinstaller --noconfirm `
    --workpath "$build\work" --distpath dist packaging\app\jargon.spec }

Write-Host "==> Making the installer"
$root = (Get-Location).Path
Invoke-Native { & $iscc /Q "/DAppDir=$root\dist\jargon" "/DIconFile=$root\$build\work\jargon\jargon.ico" `
    "/DOutputDir=$root\dist" packaging\app\jargon.iss }

Write-Host "Built dist\Jargon-Setup.exe"
