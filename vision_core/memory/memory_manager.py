import socket
from typing import List, Dict, Any, Optional, Tuple
from .world_state import WorldState
from vision_core.models.types import ObservationStatus
from vision_core.verification.system_probes import SystemProbes


class MemoryManager:
    """
    Maintains Action History, Canonical World State, and Planner State.
    Uses deterministic OS probes to synchronize real environment state.
    """
    def __init__(self):
        self.world_state = WorldState()
        self.action_history: List[Dict[str, Any]] = []

    def log_action(self, node_id: str, status: str, error: str = ""):
        self.action_history.append({
            "node_id": node_id,
            "status": status,
            "error": error
        })

    def sync_os_state(self):
        """
        Dynamically queries OS and plugin state without hardcoded dummy values.
        Populates the centralized observation ledger in WorldState.
        """
        # 1. Processes
        try:
            import psutil
            procs = set()
            for p in psutil.process_iter(['name']):
                try:
                    name = p.info.get('name')
                    if name:
                        procs.add(name.lower())
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                    pass
            if procs:
                self.world_state.running_processes.update(procs)
                self.world_state.processes.update(procs)
                self.world_state.record_observation(
                    entity="processes",
                    value=list(procs),
                    source="psutil.process_iter",
                    status=ObservationStatus.OBSERVED
                )
        except Exception as e:
            self.world_state.record_observation(
                entity="processes",
                value=[],
                source="psutil.process_iter",
                status=ObservationStatus.UNKNOWN,
                error=str(e)
            )

        # 2. Network Adapters & Status
        try:
            has_up, adapters, err = SystemProbes.query_network_adapter()
            self.world_state.network_adapters = adapters
            status = ObservationStatus.OBSERVED if not err else ObservationStatus.UNKNOWN
            self.world_state.record_observation(
                entity="network_adapters",
                value=adapters,
                source="SystemProbes.query_network_adapter",
                status=status,
                error=err
            )
            for ad_name, ad_meta in adapters.items():
                self.world_state.record_observation(
                    entity=f"adapter:{ad_name.lower()}",
                    value=ad_meta,
                    source="SystemProbes.query_network_adapter",
                    status=ObservationStatus.OBSERVED
                )
        except Exception as e:
            self.world_state.record_observation(
                entity="network_adapters",
                value={},
                source="SystemProbes.query_network_adapter",
                status=ObservationStatus.UNKNOWN,
                error=str(e)
            )

        # 3. Internet Connectivity check
        try:
            s = socket.create_connection(("8.8.8.8", 53), timeout=0.2)
            s.close()
            self.world_state.internet_connectivity = True
            self.world_state.record_observation(
                entity="internet_connectivity",
                value=True,
                source="socket.create_connection(8.8.8.8:53)",
                status=ObservationStatus.OBSERVED
            )
        except Exception:
            self.world_state.internet_connectivity = False
            self.world_state.record_observation(
                entity="internet_connectivity",
                value=False,
                source="socket.create_connection(8.8.8.8:53)",
                status=ObservationStatus.OBSERVED
            )

        # 4. Windows & Titles
        try:
            titles = SystemProbes.query_window_titles()
            if titles:
                self.world_state.window_titles.update(titles)
                self.world_state.windows.update(titles)
                self.world_state.record_observation(
                    entity="window_titles",
                    value=titles,
                    source="SystemProbes.query_window_titles",
                    status=ObservationStatus.OBSERVED
                )
            fg_title = SystemProbes.query_foreground_window_title()
            if fg_title:
                self.world_state.active_window = fg_title
                self.world_state.focused_window = fg_title
                self.world_state.record_observation(
                    entity="active_window",
                    value=fg_title,
                    source="SystemProbes.query_foreground_window_title",
                    status=ObservationStatus.OBSERVED
                )
        except Exception as e:
            self.world_state.record_observation(
                entity="window_titles",
                value=[],
                source="SystemProbes.query_window_titles",
                status=ObservationStatus.UNKNOWN,
                error=str(e)
            )

        # 5. Sync active browser state from plugin if running
        try:
            from vision_core.capabilities.library import _browser_plugin_instance
            if _browser_plugin_instance:
                self.world_state.browser_state = _browser_plugin_instance.state
                if _browser_plugin_instance.state.current_url:
                    self.world_state.browser_urls.add(_browser_plugin_instance.state.current_url)
                    self.world_state.current_url = _browser_plugin_instance.state.current_url
                if _browser_plugin_instance.state.browser_name:
                    self.world_state.browser = _browser_plugin_instance.state.browser_name
        except Exception:
            pass

    def query_service(self, service_name: str) -> Tuple[Optional[str], Optional[str]]:
        """Queries actual Windows Service Manager and records typed observation."""
        status, err = SystemProbes.query_service_status(service_name)
        obs_status = ObservationStatus.OBSERVED if status and status != "UNKNOWN" else ObservationStatus.UNKNOWN
        if status:
            self.world_state.services[service_name.lower()] = status
        self.world_state.record_observation(
            entity=f"service:{service_name.lower()}",
            value=status,
            source="SystemProbes.query_service_status",
            status=obs_status,
            error=err
        )
        return status, err

    def query_registry(self, root_key: str, subkey: str, value_name: str) -> Tuple[bool, Any, Optional[int], Optional[str]]:
        """Queries actual Windows Registry and records typed observation."""
        found, val_data, val_type, err = SystemProbes.query_registry_value(root_key, subkey, value_name)
        entity_key = f"registry:{root_key}\\{subkey}\\{value_name}".lower()
        obs_status = ObservationStatus.OBSERVED if not err else ObservationStatus.UNKNOWN
        self.world_state.record_observation(
            entity=entity_key,
            value={"found": found, "data": val_data, "type": val_type},
            source="SystemProbes.query_registry_value",
            status=obs_status,
            error=err
        )
        return found, val_data, val_type, err

    def query_file(self, path: str, expected_hash: Optional[str] = None) -> Tuple[bool, Dict[str, Any], Optional[str]]:
        """Queries actual filesystem state and records typed observation."""
        valid, meta, err = SystemProbes.query_file_state(path, expected_hash=expected_hash)
        obs_status = ObservationStatus.OBSERVED if not err else ObservationStatus.UNKNOWN
        self.world_state.record_observation(
            entity=f"file:{os.path.abspath(path).lower()}",
            value=meta,
            source="SystemProbes.query_file_state",
            status=obs_status,
            error=err
        )
        return valid, meta, err

    def refresh_state(self):
        """Forces a clean environment state synchronization."""
        self.sync_os_state()

    def update_planner_state(self, current_node: Optional[str], completed_nodes: List[str], pending_nodes: List[str]):
        """Synchronizes the WorldState with the Planner's current DAG."""
        self.world_state.current_node = current_node
        self.world_state.completed_nodes = completed_nodes
        self.world_state.pending_nodes = pending_nodes
