import json
import subprocess
from typing import Any, Dict, List


def collect_audio_evidence() -> Dict[str, Any]:
    """
    Collects real Windows audio subsystem evidence:
    - Default playback device, mute state, volume level via pycaw (or PowerShell fallback)
    - Windows Audio service status (Audiosrv, AudioEndpointBuilder)
    - Audio output device list
    """
    data: Dict[str, Any] = {}

    # Pycaw audio inspection
    try:
        from pycaw.pycaw import AudioUtilities
        devices = AudioUtilities.GetSpeakers()
        if devices:
            # Check volume & mute
            interface = devices.Activate(
                __import__("pycaw.pycaw", fromlist=["IAudioEndpointVolume"]).IAudioEndpointVolume._iid_,
                0,
                None,
            )
            volume = __import__("comtypes").cast(
                interface,
                __import__("pycaw.pycaw", fromlist=["IAudioEndpointVolume"]).IAudioEndpointVolume,
            )
            data["master_volume_scalar"] = round(volume.GetMasterVolumeLevelScalar() * 100, 1)
            data["is_muted"] = bool(volume.GetMute())
            data["pycaw_detected"] = True
    except Exception as e:
        data["pycaw_status"] = f"Pycaw query error or no active endpoints: {e}"

    # Audio Services Status
    try:
        ps_svc = "Get-Service -Name Audiosrv, AudioEndpointBuilder | Select-Object Name, Status, StartType | ConvertTo-Json -Compress"
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_svc], capture_output=True, text=True, timeout=5)
        if res.returncode == 0 and res.stdout.strip():
            parsed_svc = json.loads(res.stdout)
            if isinstance(parsed_svc, dict):
                parsed_svc = [parsed_svc]
            data["audio_services"] = parsed_svc
        else:
            data["audio_services"] = []
    except Exception as e:
        data["services_error"] = str(e)

    # Audio Devices list via PnP
    try:
        ps_dev = (
            "Get-PnpDevice -Class Media -Status OK | Select-Object FriendlyName, Status, InstanceId "
            "| ConvertTo-Json -Compress"
        )
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_dev], capture_output=True, text=True, timeout=5)
        if res.returncode == 0 and res.stdout.strip():
            parsed_dev = json.loads(res.stdout)
            if isinstance(parsed_dev, dict):
                parsed_dev = [parsed_dev]
            data["audio_devices"] = parsed_dev[:10]
        else:
            data["audio_devices"] = []
    except Exception as e:
        data["devices_error"] = str(e)

    return data

