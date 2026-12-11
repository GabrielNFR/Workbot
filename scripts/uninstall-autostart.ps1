<#
Removes the Startup entry created by install-autostart.ps1.
It does not kill an already running daemon.

  powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\uninstall-autostart.ps1
#>

$ErrorActionPreference = "Stop"

$target = Join-Path ([Environment]::GetFolderPath("Startup")) "WorkBot.vbs"

if (Test-Path $target) {
  Remove-Item $target -Force
  Write-Host "Inicializacao automatica removida: $target"
}
else {
  Write-Host "Nada para remover: $target nao existe."
}
