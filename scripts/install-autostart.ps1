<#
Installs WorkBot to start at logon using the per-user Startup folder.
No admin and no Task Scheduler permissions required.

  powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install-autostart.ps1

Creates %APPDATA%\...\Startup\WorkBot.vbs, which launches the hidden daemon
through scripts\workbot.ps1 (that launcher loads secrets and the CA bundle).

Remove with uninstall-autostart.ps1.
#>
param(
  [string]$ProjectRoot = (Split-Path -Parent $PSScriptRoot)
)

$ErrorActionPreference = "Stop"

$launcher = Join-Path $ProjectRoot "scripts\workbot.ps1"
if (-not (Test-Path $launcher)) {
  throw "launcher not found at $launcher"
}

$startup = [Environment]::GetFolderPath("Startup")
$target = Join-Path $startup "WorkBot.vbs"

$content = @"
Set sh = CreateObject("WScript.Shell")
sh.Run "powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File ""$launcher"" daemon", 0, False
"@

Set-Content -Path $target -Value $content -Encoding ASCII
Write-Host "Autostart installed at:"
Write-Host "  $target"
Write-Host "On the next login WorkBot starts by itself, without a window."
