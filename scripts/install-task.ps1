<#
Registers the WorkBot daemon to start at logon (no admin required).

  .\scripts\install-task.ps1 -Python "C:\path\to\pythonw.exe"

Run once. Uninstall with uninstall-task.ps1.
#>
param(
  [string]$Python = "pythonw",
  [string]$ProjectRoot = (Split-Path -Parent $PSScriptRoot),
  [string]$TaskName = "WorkBot"
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path (Join-Path $ProjectRoot "config.toml"))) {
  throw "config.toml nao encontrado em $ProjectRoot. Copie config.example.toml primeiro."
}

$action = New-ScheduledTaskAction `
  -Execute $Python `
  -Argument "-m workbot daemon" `
  -WorkingDirectory $ProjectRoot

$trigger = New-ScheduledTaskTrigger -AtLogOn

$settings = New-ScheduledTaskSettingsSet `
  -AllowStartIfOnBatteries `
  -DontStopIfGoingOnBatteries `
  -RestartCount 3 `
  -RestartInterval (New-TimeSpan -Minutes 5) `
  -ExecutionTimeLimit (New-TimeSpan -Days 0)

Register-ScheduledTask `
  -TaskName $TaskName `
  -Action $action `
  -Trigger $trigger `
  -Settings $settings `
  -Description "WorkBot: alertas de vagas do Upwork filtrados por IA" `
  -Force | Out-Null

Write-Host "Tarefa '$TaskName' registrada. Inicie com: Start-ScheduledTask -TaskName $TaskName"
