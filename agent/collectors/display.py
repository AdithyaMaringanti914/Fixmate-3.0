import json
import subprocess
from typing import Any, Dict, List


def collect_display_evidence() -> Dict[str, Any]:
    """
    Collects real display and GPU evidence:
    - Display resolutions & refresh rates
    - GPU models & driver versions
    - Monitor count and configuration
    """
    data: Dict[str, Any] = {}

    # GPU details via Win32_VideoController
    try:
        ps_gpu = (
            "Get-CimInstance Win32_VideoController | "
            "Select-Object Name, DriverVersion, CurrentHorizontalResolution, CurrentVerticalResolution, CurrentRefreshRate, VideoProcessor "
            "| ConvertTo-Json -Compress"
        )
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_gpu], capture_output=True, text=True, timeout=5)
        if res.returncode == 0 and res.stdout.strip():
            parsed_gpu = json.loads(res.stdout)
            if isinstance(parsed_gpu, dict):
                parsed_gpu = [parsed_gpu]
            data["gpus"] = parsed_gpu
        else:
            data["gpus"] = []
    except Exception as e:
        data["gpu_error"] = str(e)

    # Monitor configurations
    try:
        ps_mon = (
            "Get-CimInstance Win32_DesktopMonitor | "
            "Select-Object DeviceID, ScreenWidth, ScreenHeight "
            "| ConvertTo-Json -Compress"
        )
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_mon], capture_output=True, text=True, timeout=4)
        if res.returncode == 0 and res.stdout.strip():
            parsed_mon = json.loads(res.stdout)
            if isinstance(parsed_mon, dict):
                parsed_mon = [parsed_mon]
            data["monitors"] = parsed_mon
        else:
            data["monitors"] = []
        data["monitor_count"] = len(data["monitors"]) if data.get("monitors") else 1
    except Exception as e:
        data["monitors_error"] = str(e)

    return data

