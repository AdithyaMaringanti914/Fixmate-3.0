<#
.SYNOPSIS
    Safely uninstall FIXMATE-owned WFP filters and disable FIXMATE firewall rules.
    NEVER touches unrelated WFP providers or Windows Defender Firewall.
#>
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root

Write-Host "[1/2] Cleaning up FIXMATE-owned WFP filters and disabling FIXMATE rules..."
python -c "from wfp_firewall.manager import FixmateFirewallManager; m = FixmateFirewallManager(); print(m.emergency_disable(actor='uninstaller'))"

Write-Host "[2/2] Confirming Windows Defender Firewall status..."
netsh advfirewall show allprofiles state | Select-String -Pattern 'Profile|State'
Write-Host "[OK] FIXMATE WFP objects cleaned up safely."
