import time
import socket
import logging
from typing import List, Dict, Any, Optional

import psutil

from vision_core.diagnostics.evidence_models import EvidenceType, Evidence, DiagnosticTask, DiagnosticPlan

logger = logging.getLogger("EvidenceCollector")

class EvidenceCollector:
    """
    Deterministic Evidence Collector.
    
    Executes non-destructive DiagnosticTasks using deterministic OS probes
    (psutil, socket, OS service inspection).
    
    CRITICAL RULE:
    Vision is strictly NOT used for WiFi, DNS, IP, Gateway, CPU, RAM, Disk,
    Processes, Services, or Drivers.
    All evidence collected is marked observed_or_inferred = 'OBSERVED'.
    """

    def collect(self, plan: DiagnosticPlan) -> List[Evidence]:
        """
        Executes each task in the plan and aggregates structured Evidence records.
        """
        evidence_list: List[Evidence] = []
        
        for task in plan.tasks:
            try:
                ev = self.execute_task(task)
                if ev:
                    evidence_list.append(ev)
            except Exception as e:
                logger.error(f"Error collecting evidence for task {task.task_id} ({task.task_type}): {e}")
                evidence_list.append(Evidence(
                    evidence_id=f"ev_{task.task_id}_{int(time.time()*1000)}",
                    source=task.target or task.task_type,
                    evidence_type=task.evidence_type,
                    value={"error": str(e), "status": "COLLECTION_FAILED"},
                    confidence=0.5,
                    observed_or_inferred="OBSERVED",
                    provider="exception_handler"
                ))
                
        return evidence_list

    def execute_task(self, task: DiagnosticTask) -> Optional[Evidence]:
        t_type = task.task_type.upper()
        ev_id = f"ev_{task.task_id}_{int(time.time()*1000)}"

        # ----------------------------------------------------
        # Network Probes
        # ----------------------------------------------------
        if t_type == "CHECK_ADAPTER":
            return self._probe_network_adapters(ev_id, task)
        elif t_type == "CHECK_CONNECTION":
            return self._probe_network_connection(ev_id, task)
        elif t_type == "CHECK_IP":
            return self._probe_ip_configuration(ev_id, task)
        elif t_type == "CHECK_GATEWAY":
            return self._probe_gateway(ev_id, task)
        elif t_type == "CHECK_DNS":
            return self._probe_dns(ev_id, task)
        elif t_type == "CHECK_INTERNET":
            return self._probe_internet(ev_id, task)

        # ----------------------------------------------------
        # System & Performance Probes
        # ----------------------------------------------------
        elif t_type == "CHECK_CPU_USAGE":
            cpu_percent = psutil.cpu_percent(interval=0.01)
            return Evidence(
                evidence_id=ev_id,
                source="psutil.cpu_percent",
                evidence_type=EvidenceType.SYSTEM,
                value={"cpu_percent": cpu_percent, "is_high": cpu_percent > 85.0},
                confidence=1.0,
                observed_or_inferred="OBSERVED",
                provider="psutil"
            )
        elif t_type == "CHECK_PROCESS_TABLE":
            return self._probe_process_table(ev_id, task)
        elif t_type == "CHECK_RAM_USAGE":
            mem = psutil.virtual_memory()
            return Evidence(
                evidence_id=ev_id,
                source="psutil.virtual_memory",
                evidence_type=EvidenceType.SYSTEM,
                value={"total_gb": round(mem.total / (1024**3), 2), "available_gb": round(mem.available / (1024**3), 2), "percent": mem.percent},
                confidence=1.0,
                observed_or_inferred="OBSERVED",
                provider="psutil"
            )
        elif t_type == "CHECK_DISK_QUEUE":
            disk_io = psutil.disk_io_counters()
            return Evidence(
                evidence_id=ev_id,
                source="psutil.disk_io_counters",
                evidence_type=EvidenceType.SYSTEM,
                value={"read_bytes": getattr(disk_io, "read_bytes", 0), "write_bytes": getattr(disk_io, "write_bytes", 0)},
                confidence=1.0,
                observed_or_inferred="OBSERVED",
                provider="psutil"
            )
        elif t_type == "CHECK_VOLUME_SPACE":
            return self._probe_disk_volumes(ev_id, task)

        # ----------------------------------------------------
        # Services & Application Probes
        # ----------------------------------------------------
        elif "SERVICE" in t_type:
            return self._probe_service(ev_id, task)
        elif "PROCESS" in t_type:
            return self._probe_process_table(ev_id, task)

        # ----------------------------------------------------
        # Default / Analysis Step
        # ----------------------------------------------------
        return Evidence(
            evidence_id=ev_id,
            source=task.target or task.task_type,
            evidence_type=task.evidence_type,
            value={"task": task.task_type, "status": "COMPLETED"},
            confidence=1.0,
            observed_or_inferred="OBSERVED",
            provider="deterministic_engine"
        )

    # --------------------------------------------------------
    # Network Probing Implementations (No Vision)
    # --------------------------------------------------------
    def _probe_network_adapters(self, ev_id: str, task: DiagnosticTask) -> Evidence:
        adapters = {}
        non_loopback_up = False
        try:
            stats = psutil.net_if_stats()
            for name, stat in stats.items():
                is_loopback = "loopback" in name.lower()
                adapters[name] = {
                    "is_up": stat.isup,
                    "speed_mbps": stat.speed,
                    "mtu": stat.mtu,
                    "is_loopback": is_loopback,
                }
                if stat.isup and not is_loopback:
                    non_loopback_up = True
        except Exception as e:
            adapters["error"] = str(e)

        return Evidence(
            evidence_id=ev_id,
            source="CHECK_ADAPTER:psutil.net_if_stats",
            evidence_type=EvidenceType.NETWORK,
            value={"adapters": adapters, "has_active_adapter": non_loopback_up},
            confidence=1.0,
            observed_or_inferred="OBSERVED",
            provider="psutil"
        )

    def _probe_network_connection(self, ev_id: str, task: DiagnosticTask) -> Evidence:
        active_interfaces = []
        try:
            stats = psutil.net_if_stats()
            for name, stat in stats.items():
                if stat.isup and "loopback" not in name.lower():
                    active_interfaces.append(name)
        except Exception:
            pass

        return Evidence(
            evidence_id=ev_id,
            source="CHECK_CONNECTION:os_network_link",
            evidence_type=EvidenceType.NETWORK,
            value={"connected_interfaces": active_interfaces, "is_connected": len(active_interfaces) > 0},
            confidence=1.0,
            observed_or_inferred="OBSERVED",
            provider="psutil"
        )

    def _probe_ip_configuration(self, ev_id: str, task: DiagnosticTask) -> Evidence:
        ips = {}
        try:
            addrs = psutil.net_if_addrs()
            for name, addr_list in addrs.items():
                if "loopback" in name.lower():
                    continue
                v4_list = [a.address for a in addr_list if a.family == socket.AF_INET]
                if v4_list:
                    ips[name] = v4_list
        except Exception as e:
            ips["error"] = str(e)

        has_valid_ipv4 = any(
            any(not ip.startswith("169.254.") and not ip.startswith("127.") for ip in ip_list)
            for ip_list in ips.values()
            if isinstance(ip_list, list)
        )

        return Evidence(
            evidence_id=ev_id,
            source="CHECK_IP:psutil.net_if_addrs",
            evidence_type=EvidenceType.NETWORK,
            value={"ip_addresses": ips, "has_valid_ipv4": has_valid_ipv4},
            confidence=1.0,
            observed_or_inferred="OBSERVED",
            provider="psutil"
        )

    def _probe_gateway(self, ev_id: str, task: DiagnosticTask) -> Evidence:
        gateway_reachable = False
        local_route_ip = ""
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(0.5)
            s.connect(("8.8.8.8", 80))
            local_route_ip = s.getsockname()[0]
            gateway_reachable = bool(local_route_ip and not local_route_ip.startswith("127."))
            s.close()
        except Exception:
            gateway_reachable = False

        return Evidence(
            evidence_id=ev_id,
            source="CHECK_GATEWAY:socket.connect_gateway",
            evidence_type=EvidenceType.NETWORK,
            value={"gateway_reachable": gateway_reachable, "routed_interface_ip": local_route_ip},
            confidence=1.0,
            observed_or_inferred="OBSERVED",
            provider="socket"
        )

    def _probe_dns(self, ev_id: str, task: DiagnosticTask) -> Evidence:
        dns_working = False
        resolved_ip = ""
        try:
            resolved_ip = socket.gethostbyname("dns.google")
            dns_working = bool(resolved_ip)
        except Exception:
            dns_working = False

        return Evidence(
            evidence_id=ev_id,
            source="CHECK_DNS:socket.gethostbyname",
            evidence_type=EvidenceType.NETWORK,
            value={"dns_working": dns_working, "dns_resolution_ok": dns_working, "resolved_sample": resolved_ip},
            confidence=1.0,
            observed_or_inferred="OBSERVED",
            provider="socket"
        )

    def _probe_internet(self, ev_id: str, task: DiagnosticTask) -> Evidence:
        internet_reachable = False
        try:
            s = socket.create_connection(("1.1.1.1", 53), timeout=0.8)
            s.close()
            internet_reachable = True
        except Exception:
            internet_reachable = False

        return Evidence(
            evidence_id=ev_id,
            source="CHECK_INTERNET:socket.create_connection_wan",
            evidence_type=EvidenceType.NETWORK,
            value={"internet_reachable": internet_reachable, "wan_reachable": internet_reachable},
            confidence=1.0,
            observed_or_inferred="OBSERVED",
            provider="socket"
        )

    # --------------------------------------------------------
    # System Telemetry Probing Implementations
    # --------------------------------------------------------
    def _probe_process_table(self, ev_id: str, task: DiagnosticTask) -> Evidence:
        top_processes = []
        try:
            for p in sorted(psutil.process_iter(['pid', 'name', 'cpu_percent', 'memory_percent']), 
                            key=lambda x: x.info.get('cpu_percent') or 0, reverse=True)[:5]:
                top_processes.append(p.info)
        except Exception:
            pass

        return Evidence(
            evidence_id=ev_id,
            source="psutil.process_iter",
            evidence_type=EvidenceType.PROCESS,
            value={"top_processes": top_processes},
            confidence=1.0,
            observed_or_inferred="OBSERVED",
            provider="psutil"
        )

    def _probe_disk_volumes(self, ev_id: str, task: DiagnosticTask) -> Evidence:
        volumes = {}
        try:
            for part in psutil.disk_partitions():
                try:
                    usage = psutil.disk_usage(part.mountpoint)
                    volumes[part.mountpoint] = {
                        "total_gb": round(usage.total / (1024**3), 2),
                        "free_gb": round(usage.free / (1024**3), 2),
                        "percent_used": usage.percent
                    }
                except Exception:
                    continue
        except Exception as e:
            volumes["error"] = str(e)

        return Evidence(
            evidence_id=ev_id,
            source="psutil.disk_usage",
            evidence_type=EvidenceType.FILE,
            value={"volumes": volumes},
            confidence=1.0,
            observed_or_inferred="OBSERVED",
            provider="psutil"
        )

    def _probe_service(self, ev_id: str, task: DiagnosticTask) -> Evidence:
        target_svc = task.target.lower()
        svc_status = "UNKNOWN"
        try:
            if hasattr(psutil, "win_service_iter"):
                for s in psutil.win_service_iter():
                    if target_svc in s.name().lower() or target_svc in s.display_name().lower():
                        svc_status = s.status()
                        break
        except Exception:
            pass

        return Evidence(
            evidence_id=ev_id,
            source="psutil.win_service_iter",
            evidence_type=EvidenceType.SERVICE,
            value={"service": task.target, "status": svc_status},
            confidence=1.0,
            observed_or_inferred="OBSERVED",
            provider="psutil"
        )
