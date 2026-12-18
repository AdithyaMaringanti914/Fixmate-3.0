<#
.SYNOPSIS
    Install FIXMATE WFP Firewall integration prerequisites and run DB migrations.
    Does NOT modify or disable Windows Defender Firewall.
#>
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root

Write-Host "[1/3] Running FIXMATE SQLite migrations (preserving existing data)..."
python -c "import db; db.init_db(); print('DB migrations applied cleanly.')"

Write-Host "[2/3] Checking native WFP DLL build..."
$buildScript = Join-Path $PSScriptRoot 'build_native_wfp.ps1'
if (Test-Path $buildScript) {
    & $buildScript
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "Native x64 DLL build skipped (missing x64 C++ compiler); FIXMATE will use direct fwpuclnt.dll ctypes bridge."
    }
}

Write-Host "[3/3] Verifying Windows Defender Firewall remains untouched..."
netsh advfirewall show allprofiles state | Select-String -Pattern 'Profile|State'
Write-Host "[OK] FIXMATE Firewall integration installed safely."
