# Install Jargon on Windows: the app and the model, then start it. With -StartAtLogin, also a
# Startup-folder shortcut; run again without it to remove that.
# Run from PowerShell:  powershell -ExecutionPolicy Bypass -File packaging\install-windows.ps1
param([switch]$StartAtLogin)
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "==> Installing uv"
    powershell -ExecutionPolicy Bypass -c "irm https://astral.sh/uv/install.ps1 | iex"
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
}

Write-Host "==> Installing jargon"
uv tool install --force $repo
$bin = (uv tool dir --bin).Trim()

Write-Host "==> Downloading the speech model"
& "$bin\jargon.exe" download

$link = Join-Path ([Environment]::GetFolderPath("Startup")) "Jargon.lnk"
if ($StartAtLogin) {
    Write-Host "==> Starting jargon now and at login"
    $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
    $shortcut.TargetPath = "$bin\jargonw.exe"   # no console window
    $shortcut.Arguments = "daemon"
    $shortcut.Save()
} else {
    Write-Host "==> Starting jargon now (not at login: add -StartAtLogin for that)"
    Remove-Item $link -ErrorAction SilentlyContinue
}

Start-Process -FilePath "$bin\jargonw.exe" -ArgumentList "daemon"
Write-Host "Done. Press Ctrl+Alt+J, speak, press again; the text is typed where your cursor is."
