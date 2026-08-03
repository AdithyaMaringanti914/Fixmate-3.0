import subprocess
from typing import Tuple
from vision_core.models.types import SemanticAction
from .base_executor import BaseExecutor

class OSExecutor(BaseExecutor):
    def execute(self, action: SemanticAction) -> Tuple[bool, str]:
        print(f"[OSExecutor] Executing {action.action_type} on {action.target}")
        if action.action_type == "OPEN_WIFI":
            subprocess.Popen("start ms-settings:network-wifi", shell=True)
            return True, "Opened WiFi settings"
        elif action.action_type == "CONNECT_WIFI":
            ssid = action.parameters.get("ssid")
            if not ssid:
                return False, "SSID not provided"
            subprocess.Popen(f'netsh wlan connect name="{ssid}"', shell=True)
            return True, f"Connecting to {ssid}"
            
        return False, f"Unsupported action for OSExecutor: {action.action_type}"
