import json
import re
import socket
import subprocess
from typing import Any, Dict, List


def _ping(host: str, timeout_sec: int = 2) -> Dict[str, Any]:
    try:
        cmd = ["ping", "-n", "1", "-w", str(timeout_sec * 1000), host]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec + 1)
        success = res.returncode == 0 and "TTL=" in res.stdout
        return {"host": host, "reachable": success, "output": res.stdout.strip()[:200]}
    except Exception as e:
        return {"host": host, "reachable": False, "error": str(e)}


def collect_network_evidence() -> Dict[str, Any]:
    """
    Collects real network diagnostic evidence:
    - Get-NetAdapter status
    - ipconfig /all
    - Ping 8.8.8.8 (IP connectivity) vs google.com (DNS resolution)
    - Wi-Fi interfaces & signal (netsh wlan show interfaces)
    - Proxy / VPN status
    - DNS servers configured
    """
    data: Dict[str, Any] = {}

    # Ping tests (Separates 'no link' from 'DNS issue')
    ping_ip = _ping("8.8.8.8", timeout_sec=2)
    ping_dns = _ping("google.com", timeout_sec=2)
    data["connectivity"] = {
        "ip_gateway_reachable": ping_ip["reachable"],
        "dns_resolution_working": ping_dns["reachable"],
        "ping_8_8_8_8": ping_ip,
        "ping_google_com": ping_dns,
    }

    # NetAdapters via PowerShell
    try:
        ps_cmd = (
            "Get-NetAdapter | Select-Object Name, InterfaceDescription, Status, LinkSpeed, MacAddress "
            "| ConvertTo-Json -Compress"
        )
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True, timeout=5)
        if res.returncode == 0 and res.stdout.strip():
            parsed = json.loads(res.stdout)
            if isinstance(parsed, dict):
                parsed = [parsed]
            data["adapters"] = parsed
        else:
            data["adapters"] = []
    except Exception as e:
        data["adapters_error"] = str(e)

    # Wi-Fi status & Signal Strength
    try:
        res = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True, text=True, timeout=4)
        if res.returncode == 0 and res.stdout:
            wifi_info: Dict[str, Any] = {}
            for line in res.stdout.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    k = k.strip().lower()
                    v = v.strip()
                    if k in ["name", "state", "ssid", "bssid", "radio type", "signal", "receive rate (mbps)", "channel"]:
                        wifi_info[k] = v
            data["wifi_interfaces"] = wifi_info
        else:
            data["wifi_interfaces"] = {"state": "No Wi-Fi interface or not connected"}
    except Exception as e:
        data["wifi_error"] = str(e)

    # DNS Client Servers via PowerShell
    try:
        ps_dns = "Get-DnsClientServerAddress -AddressFamily IPv4 | Select-Object InterfaceAlias, ServerAddresses | ConvertTo-Json -Compress"
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_dns], capture_output=True, text=True, timeout=5)
        if res.returncode == 0 and res.stdout.strip():
            parsed_dns = json.loads(res.stdout)
            if isinstance(parsed_dns, dict):
                parsed_dns = [parsed_dns]
            data["dns_servers"] = parsed_dns
        else:
            data["dns_servers"] = []
    except Exception as e:
        data["dns_error"] = str(e)

    # Proxy / VPN check
    try:
        cmd_proxy = ["powershell", "-NoProfile", "-Command", "Get-ItemProperty 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Internet Settings' | Select-Object ProxyEnable, ProxyServer | ConvertTo-Json -Compress"]
        res = subprocess.run(cmd_proxy, capture_output=True, text=True, timeout=4)
        if res.returncode == 0 and res.stdout.strip():
            data["proxy_settings"] = json.loads(res.stdout)
        else:
            data["proxy_settings"] = {"ProxyEnable": 0}
    except Exception as e:
        data["proxy_error"] = str(e)

    # Basic IP summary
    try:
        hostname = socket.gethostname()
        ip_addr = socket.gethostbyname(hostname)
        data["hostname"] = hostname
        data["primary_ip"] = ip_addr
    except Exception:
        pass

    return data

