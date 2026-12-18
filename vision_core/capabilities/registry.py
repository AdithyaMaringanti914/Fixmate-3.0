from typing import Dict
from .base import BaseCapability
from .library import *
from .library import OpenWindowsSettings, NavigateWindowsSettings

class CapabilityRegistry:
    def __init__(self):
        self.capabilities: Dict[str, BaseCapability] = {
            "OpenApplication": OpenApplication(),
            "CloseApplication": CloseApplication(),
            "OpenBrowser": OpenBrowser(),
            "NavigateURL": NavigateURL(),
            "FocusAddressBar": FocusAddressBar(),
            "TypeURL": TypeURL(),
            "PressEnter": PressEnter(),
            "WaitForPageLoad": WaitForPageLoad(),
            "VerifyURL": VerifyURL(),
            "RefreshPage": RefreshPage(),
            "NewTab": NewTab(),
            "CloseTab": CloseTab(),
            "SwitchTab": SwitchTab(),
            "LocatePageControl": LocatePageControl(),
            "ComposeEmail": ComposeEmail(),
            "ConnectWiFi": ConnectWiFi(),
            "OpenExplorer": OpenExplorer(),
            "OpenSettings": OpenSettings(),
            "SearchWindows": SearchWindows(),
            "Copy": Copy(),
            "Paste": Paste(),
            "Rename": Rename(),
            "Delete": Delete(),
            "Move": Move(),
            "Download": Download(),
            "Upload": Upload(),
            "TypeText": TypeText(),
            "Type": TypeText(),
            "SystemDiagnosticCapability": SystemDiagnosticCapability(),
            "DiagnosticCapability": SystemDiagnosticCapability(),
            "Diagnose": SystemDiagnosticCapability(),
            "Check": SystemDiagnosticCapability(),
            # System command execution and remediation
            "ExecuteSystemCommand": ExecuteSystemCommand(),
            "ExecuteCommand": ExecuteSystemCommand(),
            "Remediate": ExecuteSystemCommand(),
            "RemediationCapability": ExecuteSystemCommand(),
            "SystemCommand": ExecuteSystemCommand(),
            # Windows Settings navigation
            "OpenWindowsSettings": OpenWindowsSettings(),
            "NavigateWindowsSettings": NavigateWindowsSettings(),
            # Workflow state control & completion
            "WaitForState": WaitForStateCapability(),
            "Wait": WaitForStateCapability(),
            "VerifyState": VerifyStateCapability(),
            "Verify": VerifyStateCapability(),
            "CompleteTask": CompleteTaskCapability(),
            "Complete": CompleteTaskCapability(),
        }

    def get_capability(self, name: str) -> BaseCapability:
        if name in self.capabilities:
            return self.capabilities[name]
        return UnknownCapability(name)

    def has_capability(self, name: str) -> bool:
        return name in self.capabilities

    def register_capability(self, name: str, capability: BaseCapability):
        self.capabilities[name] = capability
