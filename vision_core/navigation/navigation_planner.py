"""
NavigationPlanner
=================
Converts a DestinationResult into an ordered list of NavigationContracts
— one per FSM execution node.

Implements:
- Idempotency: checks WorldState to skip already-open destinations.
- Route A: Windows Settings URI (ms-settings:)
- Route B: Native UI navigation fallback
- Explicit execution contracts with preconditions and verification methods.
"""
from dataclasses import dataclass, field
from typing import List, Optional, Any
from vision_core.navigation.destination_classifier import DestinationResult, DestinationType, NavigationRoute


@dataclass
class NavigationContract:
    """
    Full execution contract for a single navigation node.
    This is what gets converted into a TaskNode in the DAG.
    """
    node_id: str
    intent: str                     # "NAVIGATE" | "OPEN" | "VERIFY"
    destination_type: str
    canonical_target: str
    execution_method: str           # mirrors NavigationRoute
    uri: Optional[str]
    expected_state: str
    verification_method: str
    timeout: int = 10
    retry_policy: str = "SWITCH_ROUTE"
    recovery_strategy: str = "FALLBACK_NATIVE_UI"
    risk_level: str = "LOW"
    # Capability to use in the registry
    capability: str = "OpenApplication"
    # Raw target for the SemanticAction
    action_target: str = ""


class NavigationPlanner:
    """
    Converts classified DestinationResults into ordered NavigationContracts.

    Usage:
        planner = NavigationPlanner()
        contracts = planner.plan(destination_result, world_state=ws)
    """

    def plan(
        self,
        result: DestinationResult,
        world_state: Optional[Any] = None
    ) -> List[NavigationContract]:
        """
        Build navigation contracts for the classified destination.

        Args:
            result: classified DestinationResult
            world_state: optional WorldState for idempotency checks

        Returns:
            Ordered list of NavigationContracts to convert into TaskNodes.
        """
        print(f"[NavigationPlanner] Planning for type={result.destination_type.value} target='{result.canonical_target}'")

        if result.destination_type == DestinationType.WINDOWS_SETTINGS_PAGE:
            return self._plan_windows_settings(result, world_state)

        if result.destination_type == DestinationType.WINDOWS_CONTROL_PANEL:
            return self._plan_control_panel(result)

        if result.destination_type == DestinationType.WINDOWS_SHELL:
            return self._plan_shell(result)

        # WEBSITE / BROWSER_TAB — delegate to existing browser pipeline
        if result.destination_type == DestinationType.WEBSITE:
            return self._plan_website(result)

        # APPLICATION
        if result.destination_type == DestinationType.APPLICATION:
            return self._plan_app_launch(result)

        # UNKNOWN — return empty, let the caller handle gracefully
        print(f"[NavigationPlanner] WARNING: Unknown destination type for '{result.raw_target}'. No contracts generated.")
        return []

    # ── Windows Settings ─────────────────────────────────────────────────────

    def _plan_windows_settings(
        self,
        result: DestinationResult,
        world_state: Optional[Any]
    ) -> List[NavigationContract]:
        contracts: List[NavigationContract] = []

        # Idempotency: check if Settings is already open on the target page
        settings_already_open = False
        if world_state is not None:
            titles = getattr(world_state, "window_titles", set())
            procs = getattr(world_state, "running_processes", set())
            settings_already_open = any(
                "settings" in t.lower() for t in titles
            ) or any(
                p in procs for p in {"systemsettings.exe", "systemsettingsadminflows.exe"}
            )

        if settings_already_open:
            print(f"[NavigationPlanner] Settings already open — skipping open step (idempotent).")
        else:
            # Contract 1: Open Settings (if not already open)
            contracts.append(NavigationContract(
                node_id="open_settings",
                intent="OPEN",
                destination_type="WINDOWS_SETTINGS_PAGE",
                canonical_target="settings_root",
                execution_method="APP_LAUNCH",
                uri="ms-settings:",
                expected_state="SETTINGS_WINDOW_OPEN",
                verification_method="PROCESS_RUNNING",
                capability="OpenWindowsSettings",
                action_target="Windows Settings",
                timeout=8,
            ))

        # Contract 2: Navigate to the specific Settings page
        uri = result.uri or f"ms-settings:{result.canonical_target}"
        contracts.append(NavigationContract(
            node_id=f"navigate_{result.canonical_target}",
            intent="NAVIGATE",
            destination_type="WINDOWS_SETTINGS_PAGE",
            canonical_target=result.canonical_target,
            execution_method="WINDOWS_URI",
            uri=uri,
            expected_state=f"{result.canonical_target.upper()}_SETTINGS_OPEN",
            verification_method="WINDOWS_SETTINGS_PAGE_VERIFY",
            capability="NavigateWindowsSettings",
            action_target=result.raw_target,
            timeout=10,
            recovery_strategy="FALLBACK_NATIVE_UI",
        ))

        print(f"[NavigationPlanner] Generated {len(contracts)} contract(s) for Windows Settings → '{result.canonical_target}'")
        return contracts

    def _plan_control_panel(self, result: DestinationResult) -> List[NavigationContract]:
        return [NavigationContract(
            node_id="open_control_panel",
            intent="OPEN",
            destination_type="WINDOWS_CONTROL_PANEL",
            canonical_target=result.canonical_target,
            execution_method="APP_LAUNCH",
            uri=None,
            expected_state="CONTROL_PANEL_OPEN",
            verification_method="WINDOW_OPEN",
            capability="OpenApplication",
            action_target=result.raw_target,
        )]

    def _plan_shell(self, result: DestinationResult) -> List[NavigationContract]:
        return [NavigationContract(
            node_id="open_shell",
            intent="OPEN",
            destination_type="WINDOWS_SHELL",
            canonical_target=result.canonical_target,
            execution_method="WINDOWS_SHELL",
            uri=None,
            expected_state="EXPLORER_OPEN",
            verification_method="WINDOW_OPEN",
            capability="OpenApplication",
            action_target=result.raw_target,
        )]

    def _plan_website(self, result: DestinationResult) -> List[NavigationContract]:
        return [NavigationContract(
            node_id="navigate_website",
            intent="NAVIGATE",
            destination_type="WEBSITE",
            canonical_target=result.canonical_target,
            execution_method="BROWSER",
            uri=result.uri,
            expected_state="BROWSER_ON_TARGET_URL",
            verification_method="URL_MATCH",
            capability="NavigateURL",
            action_target=result.uri or result.raw_target,
        )]

    def _plan_app_launch(self, result: DestinationResult) -> List[NavigationContract]:
        return [NavigationContract(
            node_id="launch_app",
            intent="OPEN",
            destination_type="APPLICATION",
            canonical_target=result.canonical_target,
            execution_method="APP_LAUNCH",
            uri=None,
            expected_state="APP_WINDOW_OPEN",
            verification_method="WINDOW_OPEN",
            capability="OpenApplication",
            action_target=result.raw_target,
        )]
