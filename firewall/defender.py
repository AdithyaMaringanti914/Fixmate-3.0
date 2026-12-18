"""
Read-only Windows Defender Firewall status inspection.

SECURITY INVARIANT:
This module NEVER modifies, disables, or alters Windows Defender Firewall rules or profiles.
"""

from __future__ import annotations

import os
import re
import subprocess
from datetime import datetime, timezone
from typing import Any, Dict


def check_windows_defender_firewall() -> Dict[str, Any]:
    """
    Query Windows Defender Firewall profile states (Domain, Private, Public) in read-only mode.
    Returns structured status including whether any profile is active.
    """
    result: Dict[str, Any] = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "platform": os.name,
        "available": False,
        "any_profile_on": False,
        "all_profiles_on": False,
        "profiles": {
            "domain": "UNKNOWN",
            "private": "UNKNOWN",
            "public": "UNKNOWN",
        },
        "error": "",
    }
    if os.name != "nt":
        result["error"] = "Windows Defender Firewall check is only supported on Windows."
        return result

    try:
        proc = subprocess.run(
            ["netsh", "advfirewall", "show", "allprofiles", "state"],
            shell=False,
            capture_output=True,
            text=True,
            timeout=6,
        )
        if proc.returncode != 0:
            result["error"] = (proc.stderr or proc.stdout or "netsh returned non-zero").strip()[:300]
            return result

        current_profile = None
        for raw_line in proc.stdout.splitlines():
            line = raw_line.strip()
            lower = line.lower()
            if "domain profile" in lower:
                current_profile = "domain"
            elif "private profile" in lower:
                current_profile = "private"
            elif "public profile" in lower:
                current_profile = "public"
            elif current_profile and lower.startswith("state"):
                m = re.search(r"\b(on|off)\b", lower)
                if m:
                    result["profiles"][current_profile] = m.group(1).upper()

        states = list(result["profiles"].values())
        known = [s for s in states if s in ("ON", "OFF")]
        result["available"] = bool(known)
        result["any_profile_on"] = any(s == "ON" for s in known)
        result["all_profiles_on"] = bool(known) and all(s == "ON" for s in known)
    except Exception as exc:
        result["error"] = str(exc)[:300]

    return result
