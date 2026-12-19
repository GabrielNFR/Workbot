<#
One-command Windows setup for a fresh WorkBot clone.

  .\scripts\bootstrap.cmd
  .\scripts\bootstrap.cmd -Check

The normal flow detects Python 3.11+, runs `workbot init` when config/profile
do not exist, prompts for secrets with hidden input, saves them to the user
environment only after confirmation, runs config-check/selftest, and offers
backfill and autostart. It never installs Python or downloads scripts.

-Check is non-interactive and side-effect free; it is used by Windows CI.
#>

param(
  [switch]$Check,
  [string]$ProjectRoot = (Split-Path -Parent $PSScriptRoot)
)

$ErrorActionPreference = "Stop"

function Invoke-Launcher {
  param([string[]]$Arguments)
  $output = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $launcher @Arguments
  $exitCode = $LASTEXITCODE
  foreach ($line in @($output)) {
    Write-Host $line
  }
  return $exitCode
}

try {
  $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
  $launcher = Join-Path $ProjectRoot "scripts\workbot.ps1"
  . (Join-Path $ProjectRoot "scripts\python-detect.ps1")

  $pythonInfo = Resolve-WorkBotPython -ProjectRoot $ProjectRoot
  Write-Host "Python: $($pythonInfo.Python) ($($pythonInfo.Version))"

  if ($Check) {
    foreach ($relative in @(
      "scripts\workbot.ps1",
      "scripts\workbot.cmd",
      "scripts\install-autostart.ps1",
      "scripts\python-detect.ps1",
      "scripts\bootstrap_config.py"
    )) {
      $requiredPath = Join-Path $ProjectRoot $relative
      if (-not (Test-Path -LiteralPath $requiredPath)) {
        throw "Required file not found: $requiredPath"
      }
    }

    $code = Invoke-Launcher -Arguments @("version")
    if ($code -ne 0) {
      throw "workbot launcher check failed with exit code $code."
    }
    Write-Host "bootstrap check ok"
    exit 0
  }

  $configPath = Join-Path $ProjectRoot "config.toml"
  $profilePath = Join-Path $ProjectRoot "profile.toml"
  $hasConfig = Test-Path -LiteralPath $configPath
  $hasProfile = Test-Path -LiteralPath $profilePath

  if ($hasConfig -xor $hasProfile) {
    throw "Only one of config.toml/profile.toml exists. Fix or remove the partial setup, then rerun bootstrap."
  }

  if (-not $hasConfig) {
    Write-Host "Creating config.toml and profile.toml with workbot init..."
    Push-Location $ProjectRoot
    try {
      & $pythonInfo.Python -m workbot init --config $configPath --profile $profilePath
      $code = $LASTEXITCODE
    }
    finally {
      Pop-Location
    }
    if ($code -ne 0) {
      throw "workbot init exited with code $code. No secrets were changed."
    }
    if (-not (Test-Path -LiteralPath $configPath) -or -not (Test-Path -LiteralPath $profilePath)) {
      throw "workbot init did not create both config.toml and profile.toml."
    }
  }

  [Environment]::SetEnvironmentVariable("WORKBOT_CONFIG", $configPath, "User")
  [Environment]::SetEnvironmentVariable("WORKBOT_PROFILE", $profilePath, "User")
  [Environment]::SetEnvironmentVariable("WORKBOT_CONFIG", $configPath, "Process")
  [Environment]::SetEnvironmentVariable("WORKBOT_PROFILE", $profilePath, "Process")
  Write-Host "Registered config/profile paths for the installed workbot command:"
  Write-Host "  WORKBOT_CONFIG=$configPath"
  Write-Host "  WORKBOT_PROFILE=$profilePath"

  $secretReader = Join-Path $ProjectRoot "scripts\bootstrap_config.py"
  $secretJson = & $pythonInfo.Python $secretReader $configPath 2>&1
  if ($LASTEXITCODE -ne 0) {
    throw "Could not read the generated config for secret names: $secretJson"
  }
  $secretEntries = @($secretJson | ConvertFrom-Json)

  $updates = @{}
  foreach ($entry in $secretEntries) {
    $name = ([string]$entry.name).Trim()
    if (-not $name) {
      continue
    }
    $required = [bool]$entry.required
    $label = [string]$entry.label
    $existing = [Environment]::GetEnvironmentVariable($name, "User")

    $prompt = "Enter $name"
    if ($label) {
      $prompt += " ($label)"
    }
    if ($existing) {
      $prompt += " - already set; Enter keeps it"
    }
    elseif (-not $required) {
      $prompt += " - optional; Enter skips"
    }
    $prompt += ": "

    while ($true) {
      $secure = Read-Host -AsSecureString -Prompt $prompt
      $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
      try {
        $value = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
      }
      finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
      }

      if ([string]::IsNullOrEmpty($value)) {
        if ($existing -or -not $required) {
          break
        }
        Write-Host "A value is required for $name."
        continue
      }

      $updates[$name] = $value
      $value = $null
      break
    }
  }

  if ($updates.Count -gt 0) {
    Write-Host "The following environment variables will be saved to your user registry (values hidden):"
    foreach ($name in ($updates.Keys | Sort-Object)) {
      Write-Host "  $name"
    }
    $confirm = Read-Host "Save these values? [y/N]"
    if ($confirm -notmatch "^(?i:y|yes|s|sim)$") {
      Write-Host "No secrets were saved."
      exit 2
    }
    foreach ($name in $updates.Keys) {
      $value = $updates[$name]
      [Environment]::SetEnvironmentVariable($name, $value, "User")
      [Environment]::SetEnvironmentVariable($name, $value, "Process")
    }
    $value = $null
    $updates.Clear()
    Write-Host "Secrets saved to the user environment."
  }
  else {
    Write-Host "No new secrets were entered."
  }

  $code = Invoke-Launcher -Arguments @("config-check", "--imap")
  if ($code -ne 0) {
    throw "config-check failed with exit code $code."
  }
  $code = Invoke-Launcher -Arguments @("selftest")
  if ($code -ne 0) {
    throw "selftest failed with exit code $code. Fix the reported integration and rerun bootstrap before using the daemon."
  }

  $answer = Read-Host "Mark existing mail as seen now (backfill)? [y/N]"
  if ($answer -match "^(?i:y|yes|s|sim)$") {
    $code = Invoke-Launcher -Arguments @("backfill")
    if ($code -ne 0) {
      throw "backfill failed with exit code $code."
    }
  }

  $answer = Read-Host "Install autostart at logon? [y/N]"
  if ($answer -match "^(?i:y|yes|s|sim)$") {
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $ProjectRoot "scripts\install-autostart.ps1") -ProjectRoot $ProjectRoot
    if ($LASTEXITCODE -ne 0) {
      throw "autostart installer failed with exit code $LASTEXITCODE."
    }
  }

  Write-Host "Bootstrap complete."
  Write-Host "Next: .\scripts\workbot.cmd run   (or start the daemon with .\scripts\workbot.cmd daemon)"
}
catch {
  [Console]::Error.WriteLine("bootstrap: " + $_.Exception.Message)
  exit 2
}
