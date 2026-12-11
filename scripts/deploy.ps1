<#
Deploy a tagged version, with backup, checks and automatic rollback.

  .\scripts\deploy.ps1 -Tag v0.1.0 -Python "python"

No admin required. The database backup lives under %LOCALAPPDATA%\WorkBot\backups.
#>
param(
  [Parameter(Mandatory = $true)][string]$Tag,
  [string]$Python = "python",
  [string]$ProjectRoot = (Split-Path -Parent $PSScriptRoot),
  [string]$TaskName = "WorkBot"
)

$ErrorActionPreference = "Stop"
Set-Location $ProjectRoot

$dirty = git status --porcelain
if ($dirty) { throw "Dirty worktree. Commit or discard changes before deploying." }

$previous = (git describe --tags --abbrev=0 2>$null)
if (-not $previous) { $previous = (git rev-parse HEAD) }

$dataRoot = Join-Path $env:LOCALAPPDATA "WorkBot"
$backupDir = Join-Path $dataRoot "backups"
New-Item -ItemType Directory -Force $backupDir | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$db = Join-Path $dataRoot "workbot.db"
if (Test-Path $db) {
  Copy-Item $db (Join-Path $backupDir "workbot-$stamp.db")
  Write-Host "backup: $backupDir\workbot-$stamp.db"
}

function Rollback {
  Write-Host "ROLLBACK to $previous"
  git checkout $previous | Out-Null
  if (Test-Path (Join-Path $backupDir "workbot-$stamp.db")) {
    Copy-Item (Join-Path $backupDir "workbot-$stamp.db") $db -Force
  }
  Restart-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
}

Write-Host "checkout $Tag"
git fetch --tags | Out-Null
git checkout $Tag | Out-Null

Write-Host "selftest"
& $Python -m workbot selftest
if ($LASTEXITCODE -ne 0) { Rollback; throw "selftest failed" }

$task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($task) {
  Write-Host "restarting task $TaskName"
  Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
  Start-Sleep -Seconds 2
  Start-ScheduledTask -TaskName $TaskName
}
else {
  Write-Host "task '$TaskName' does not exist (autostart through Startup?)."
  Write-Host "restart the daemon manually: logoff/login or wscript on WorkBot.vbs in the Startup folder."
}

Start-Sleep -Seconds 20
& $Python -m workbot status
if ($LASTEXITCODE -ne 0) { Rollback; throw "status failed after restart" }

Write-Host "deploy of $Tag finished"
