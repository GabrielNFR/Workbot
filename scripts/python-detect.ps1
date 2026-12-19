<#
Shared Python resolver for Windows scripts.

Candidates: WORKBOT_PYTHON, msys Python, `py -3`, then `python`. Each candidate
must be Python 3.11+ and must not be the Microsoft Store app-execution stub.
Returns an object with Python (resolved executable) and Version (major.minor).
#>

function Resolve-WorkBotPython {
    param(
        [string]$ProjectRoot = ""
    )

    $candidates = New-Object System.Collections.ArrayList

    if ($env:WORKBOT_PYTHON) {
        [void]$candidates.Add([pscustomobject]@{
            Kind = "explicit"
            Command = $env:WORKBOT_PYTHON
            Prefix = @()
        })
    }
    else {
        $msys = "C:\msys64\ucrt64\bin\python.exe"
        if (Test-Path -LiteralPath $msys) {
            [void]$candidates.Add([pscustomobject]@{
                Kind = "msys"
                Command = $msys
                Prefix = @()
            })
        }

        $py = Get-Command py -ErrorAction SilentlyContinue
        if ($py) {
            [void]$candidates.Add([pscustomobject]@{
                Kind = "py"
                Command = $py.Source
                Prefix = @("-3")
            })
        }

        $python = Get-Command python -ErrorAction SilentlyContinue
        if ($python) {
            [void]$candidates.Add([pscustomobject]@{
                Kind = "python"
                Command = $python.Source
                Prefix = @()
            })
        }
    }

    $attemptNotes = @()
    foreach ($candidate in $candidates) {
        $command = [string]$candidate.Command
        if (-not $command) {
            continue
        }
        if ($command -match "(?i)windowsapps") {
            $attemptNotes += "Microsoft Store stub skipped: $command"
            continue
        }

        try {
            $probeArgs = @()
            if ($candidate.Prefix) {
                $probeArgs += @($candidate.Prefix)
            }
            $probeArgs += @(
                "-c",
                "import sys; print('{}.{}|{}'.format(sys.version_info[0], sys.version_info[1], sys.executable))"
            )
            $probe = & $command @probeArgs 2>&1
            if ($LASTEXITCODE -ne 0) {
                $attemptNotes += "$command did not run (exit $LASTEXITCODE)"
                continue
            }

            $probeLine = $probe |
                Where-Object { ([string]$_).Trim() -match "^[0-9]+\.[0-9]+\|" } |
                Select-Object -Last 1
            if (-not $probeLine) {
                $attemptNotes += "$command did not report a Python version"
                continue
            }

            $parts = ([string]$probeLine).Trim().Split("|")
            if ($parts.Length -lt 2) {
                $attemptNotes += "$command returned an unexpected probe result"
                continue
            }
            $version = [version]$parts[0]
            if ($version -lt [version]"3.11") {
                $attemptNotes += "$command is Python $($parts[0]); 3.11+ is required"
                continue
            }
            if ($parts[1] -match "(?i)windowsapps") {
                $attemptNotes += "Microsoft Store stub skipped: $($parts[1])"
                continue
            }

            return [pscustomobject]@{
                Python = [string]$parts[1]
                Version = [string]$parts[0]
            }
        }
        catch {
            $attemptNotes += "$command failed: $($_.Exception.Message)"
        }
    }

    if ($env:WORKBOT_PYTHON) {
        throw "WORKBOT_PYTHON is not a working Python 3.11+ interpreter: $env:WORKBOT_PYTHON"
    }

    $details = ""
    if ($attemptNotes.Count -gt 0) {
        $details = " Details: " + ($attemptNotes -join "; ")
    }
    throw "Python 3.11+ was not found. Install Python 3.11+ or set WORKBOT_PYTHON to a working python.exe. The Microsoft Store stub is not supported.$details"
}
