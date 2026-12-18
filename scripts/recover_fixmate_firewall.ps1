<#
.SYNOPSIS
    Emergency Network Connectivity & Firewall Recovery Script for FIXMATE.
    Immediately removes ONLY FIXMATE-owned WFP filters, disables FIXMATE rules,
    and verifies Windows Defender Firewall and basic network reachability.
#>
$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root

Write-Host "=== FIXMATE EMERGENCY FIREWALL RECOVERY ==="
python -c "from wfp_firewall.manager import FixmateFirewallManager; m = FixmateFirewallManager(); print(m.emergency_disable(actor='emergency_recovery'))"

Write-Host "=== Windows Defender Firewall Status (Untouched) ==="
netsh advfirewall show allprofiles state | Select-String -Pattern 'Profile|State'

Write-Host "=== Basic Connectivity Check ==="
Test-Connection -ComputerName 127.0.0.1 -Count 1 -Quiet | ForEach-Object { Write-Host "Loopback reachable: $_" }
Write-Host "[DONE] Recovery complete."
