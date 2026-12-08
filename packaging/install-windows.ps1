# Install Jargon on Windows: the app, the model, and a Startup-folder shortcut.
# Run from PowerShell:  powershell -ExecutionPolicy Bypass -File packaging\install-windows.ps1
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "==> Installing uv"
    powershell -ExecutionPolicy Bypass -c "irm https://astral.sh/uv/install.ps1 | iex"
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
}

Write-Host "==> Installing jargon"
uv tool install --force --overrides "$repo\packaging\uv-overrides.txt" $repo
$bin = (uv tool dir --bin).Trim()

Write-Host "==> Downloading the speech model"
& "$bin\jargon.exe" download

Write-Host "==> Starting jargon at login"
$startup = [Environment]::GetFolderPath("Startup")
$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut("$startup\Jargon.lnk")
$shortcut.TargetPath = "$bin\jargonw.exe"   # no console window
$shortcut.Arguments = "daemon"
$shortcut.Save()

Start-Process -FilePath "$bin\jargonw.exe" -ArgumentList "daemon"
Write-Host "Done. Press Ctrl+Alt+J, speak, press again; the text is typed where your cursor is."
