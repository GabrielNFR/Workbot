<#
Registers the WorkBot daemon to start at logon (no admin required).

  powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install-task.ps1

It launches scripts\workbot.ps1 hidden, which loads the secrets and the CA
bundle from the user registry before starting the daemon. Logs go to
.workbot\workbot.log.

Uninstall with uninstall-task.ps1.
#>
param(
  [string]$ProjectRoot = (Split-Path -Parent $PSScriptRoot),
  [string]$TaskName = "WorkBot"
)

$ErrorActionPreference = "Stop"

$configPath = Join-Path $ProjectRoot "config.toml"
$launcher = Join-Path $ProjectRoot "scripts\workbot.ps1"

if (-not (Test-Path $configPath)) {
  throw "config.toml nao encontrado em $ProjectRoot. Copie config.example.toml primeiro."
}
if (-not (Test-Path $launcher)) {
  throw "launcher nao encontrado em $launcher."
}

$arguments = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$launcher`" daemon"

$action = New-ScheduledTaskAction `
  -Execute "powershell.exe" `
  -Argument $arguments `
  -WorkingDirectory $ProjectRoot

$trigger = New-ScheduledTaskTrigger -AtLogOn

$settings = New-ScheduledTaskSettingsSet `
  -AllowStartIfOnBatteries `
  -DontStopIfGoingOnBatteries `
  -StartWhenAvailable `
  -MultipleInstances IgnoreNew `
  -RestartCount 3 `
  -RestartInterval (New-TimeSpan -Minutes 5) `
  -ExecutionTimeLimit ([TimeSpan]::Zero)

Register-ScheduledTask `
  -TaskName $TaskName `
  -Action $action `
  -Trigger $trigger `
  -Settings $settings `
  -Description "WorkBot: alertas de vagas do Upwork filtrados por IA" `
  -Force | Out-Null

Write-Host "Tarefa '$TaskName' registrada para iniciar no logon da sua conta."
Write-Host "Iniciar agora:  Start-ScheduledTask -TaskName $TaskName"
Write-Host "Ver estado:     Get-ScheduledTask -TaskName $TaskName | Get-ScheduledTaskInfo"
