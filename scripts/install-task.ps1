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
  throw "config.toml not found in $ProjectRoot. Copy config.example.toml first."
}
if (-not (Test-Path $launcher)) {
  throw "launcher not found at $launcher."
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
  -Description "WorkBot: Upwork job alerts filtered by rules and an LLM" `
  -Force | Out-Null

Write-Host "Task '$TaskName' registered to start at logon for your account."
Write-Host "Start now:   Start-ScheduledTask -TaskName $TaskName"
Write-Host "Check state: Get-ScheduledTask -TaskName $TaskName | Get-ScheduledTaskInfo"
