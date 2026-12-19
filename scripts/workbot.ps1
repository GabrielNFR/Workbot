<#
Launcher for WorkBot on Windows. Loads secrets and the CA bundle into the
current process, then forwards every argument to `python -m workbot`.

  .\scripts\workbot.ps1 selftest
  .\scripts\workbot.ps1 daemon
  .\scripts\workbot.ps1 --config .ci-tmp\replay.toml replay tests\fixtures\emails\sample_alert.eml

Why this exists: `setx` only affects processes started afterwards. A terminal
opened before `setx`, or a terminal inherited from another app, will not see
the variables. This wrapper reads them from the user registry every time.

If PowerShell blocks the script, use the .cmd wrapper instead:
  .\scripts\workbot.cmd selftest
#>

$ErrorActionPreference = "Stop"

$runtimeNames = @(
  "WORKBOT_IMAP_PASSWORD",
  "WORKBOT_TELEGRAM_TOKEN",
  "OPENROUTER_API_KEY",
  "DEEPSEEK_API_KEY",
  "WORKBOT_CONFIG",
  "WORKBOT_PROFILE"
)
foreach ($name in $runtimeNames) {
  if (-not [Environment]::GetEnvironmentVariable($name, "Process")) {
    $value = [Environment]::GetEnvironmentVariable($name, "User")
    if ($value) { [Environment]::SetEnvironmentVariable($name, $value, "Process") }
  }
}

if (-not $env:SSL_CERT_FILE) {
  $candidates = @(
    "C:\msys64\etc\pki\ca-trust\extracted\pem\tls-ca-bundle.pem",
    "C:\Program Files\Git\mingw64\etc\ssl\certs\ca-bundle.crt",
    "C:\msys64\usr\ssl\certs\ca-bundle.crt"
  )
  foreach ($candidate in $candidates) {
    if (Test-Path $candidate) { $env:SSL_CERT_FILE = $candidate; break }
  }
}

$projectRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot "python-detect.ps1")
try {
  $pythonInfo = Resolve-WorkBotPython -ProjectRoot $projectRoot
}
catch {
  [Console]::Error.WriteLine("workbot: " + $_.Exception.Message)
  exit 2
}
$python = $pythonInfo.Python

Push-Location $projectRoot
try {
  & $python -m workbot @args
  $code = $LASTEXITCODE
}
finally {
  Pop-Location
}
exit $code
