import time
from typing import List, Optional

from vision_core.problem.problem_domain import ProblemDomain
from vision_core.problem.problem_model import Problem
from vision_core.problem.problem_analysis import ProblemAnalysis
from vision_core.diagnostics.evidence_models import EvidenceType, DiagnosticTask, DiagnosticPlan

class DiagnosticPlanner:
    """
    Constructs non-destructive evidence collection workflows from Problem representations.
    
    CRITICAL RULE:
    A Problem must NEVER directly become a repair action.
    Every node in the DiagnosticPlan is an inspection check or analysis task.
    """

    def plan(self, problem: Problem, analysis: Optional[ProblemAnalysis] = None) -> DiagnosticPlan:
        domain = problem.domain if isinstance(problem.domain, ProblemDomain) else ProblemDomain.from_string(str(problem.domain))
        plan_id = f"diag_plan_{int(time.time()*1000)}"
        
        tasks: List[DiagnosticTask] = []
        
        if domain == ProblemDomain.NETWORK:
            tasks = self._plan_network_diagnostics(problem)
        elif domain == ProblemDomain.AUDIO:
            tasks = self._plan_audio_diagnostics(problem)
        elif domain == ProblemDomain.PERFORMANCE:
            tasks = self._plan_performance_diagnostics(problem)
        elif domain == ProblemDomain.STORAGE:
            tasks = self._plan_storage_diagnostics(problem)
        elif domain == ProblemDomain.BROWSER:
            tasks = self._plan_browser_diagnostics(problem)
        elif domain == ProblemDomain.DISPLAY:
            tasks = self._plan_display_diagnostics(problem)
        elif domain == ProblemDomain.APPLICATION:
            tasks = self._plan_application_diagnostics(problem)
        elif domain == ProblemDomain.SECURITY:
            tasks = self._plan_security_diagnostics(problem)
        elif domain == ProblemDomain.ACCOUNT:
            tasks = self._plan_account_diagnostics(problem)
        elif domain == ProblemDomain.PRINTER:
            tasks = self._plan_printer_diagnostics(problem)
        elif domain == ProblemDomain.PERIPHERAL:
            tasks = self._plan_peripheral_diagnostics(problem)
        else:
            tasks = self._plan_general_system_diagnostics(problem)

        strategy = analysis.recommended_diagnostic_strategy if analysis else "Stepwise non-destructive evidence collection."

        return DiagnosticPlan(
            plan_id=plan_id,
            problem_id=problem.problem_id,
            domain=domain,
            tasks=tasks,
            strategy=strategy
        )

    def _plan_network_diagnostics(self, problem: Problem) -> List[DiagnosticTask]:
        """
        Stepwise network evidence pipeline:
        CHECK_ADAPTER -> CHECK_CONNECTION -> CHECK_IP -> CHECK_GATEWAY -> CHECK_DNS -> CHECK_INTERNET -> ANALYZE
        """
        return [
            DiagnosticTask("t1", "CHECK_ADAPTER", "Verify network adapter status and link state", target="network_adapters", evidence_type=EvidenceType.NETWORK),
            DiagnosticTask("t2", "CHECK_CONNECTION", "Verify Wi-Fi SSID / Ethernet connection carrier", target="connection_carrier", evidence_type=EvidenceType.NETWORK, dependencies=["t1"]),
            DiagnosticTask("t3", "CHECK_IP", "Query IPv4 / IPv6 configuration and DHCP lease", target="ip_configuration", evidence_type=EvidenceType.NETWORK, dependencies=["t2"]),
            DiagnosticTask("t4", "CHECK_GATEWAY", "Test local default gateway reachability via ICMP", target="default_gateway", evidence_type=EvidenceType.NETWORK, dependencies=["t3"]),
            DiagnosticTask("t5", "CHECK_DNS", "Test DNS server reachability and hostname resolution", target="dns_servers", evidence_type=EvidenceType.NETWORK, dependencies=["t4"]),
            DiagnosticTask("t6", "CHECK_INTERNET", "Verify public internet WAN connectivity", target="wan_reachability", evidence_type=EvidenceType.NETWORK, dependencies=["t5"]),
            DiagnosticTask("t7", "ANALYZE", "Correlate collected network evidence and assess hypotheses", target="network_analysis", evidence_type=EvidenceType.SYSTEM, dependencies=["t6"]),
        ]

    def _plan_audio_diagnostics(self, problem: Problem) -> List[DiagnosticTask]:
        return [
            DiagnosticTask("t1", "CHECK_AUDIO_SERVICE", "Verify Windows Audio (Audiosrv) service state", target="Audiosrv", evidence_type=EvidenceType.SERVICE),
            DiagnosticTask("t2", "CHECK_AUDIO_ENDPOINT", "Query active default playback endpoint", target="audio_endpoints", evidence_type=EvidenceType.DEVICE, dependencies=["t1"]),
            DiagnosticTask("t3", "CHECK_VOLUME_LEVELS", "Inspect master volume and mute flags", target="volume_levels", evidence_type=EvidenceType.SYSTEM, dependencies=["t2"]),
            DiagnosticTask("t4", "CHECK_AUDIO_DRIVER", "Verify audio driver state in Device Manager", target="audio_drivers", evidence_type=EvidenceType.DEVICE, dependencies=["t3"]),
            DiagnosticTask("t5", "ANALYZE", "Synthesize audio diagnostic findings", target="audio_analysis", evidence_type=EvidenceType.SYSTEM, dependencies=["t4"]),
        ]

    def _plan_performance_diagnostics(self, problem: Problem) -> List[DiagnosticTask]:
        return [
            DiagnosticTask("t1", "CHECK_CPU_USAGE", "Sample overall CPU utilization percentage", target="cpu_utilization", evidence_type=EvidenceType.SYSTEM),
            DiagnosticTask("t2", "CHECK_PROCESS_TABLE", "Collect top CPU and RAM consuming processes", target="process_table", evidence_type=EvidenceType.PROCESS, dependencies=["t1"]),
            DiagnosticTask("t3", "CHECK_RAM_USAGE", "Inspect available physical memory and paging commit", target="memory_metrics", evidence_type=EvidenceType.SYSTEM, dependencies=["t2"]),
            DiagnosticTask("t4", "CHECK_DISK_QUEUE", "Assess disk queue length and active transfer bandwidth", target="disk_io", evidence_type=EvidenceType.SYSTEM, dependencies=["t3"]),
            DiagnosticTask("t5", "ANALYZE", "Analyze system performance bottlenecks", target="performance_analysis", evidence_type=EvidenceType.SYSTEM, dependencies=["t4"]),
        ]

    def _plan_storage_diagnostics(self, problem: Problem) -> List[DiagnosticTask]:
        return [
            DiagnosticTask("t1", "CHECK_VOLUME_SPACE", "Query volume free space and capacity for all drives", target="drive_volumes", evidence_type=EvidenceType.FILE),
            DiagnosticTask("t2", "CHECK_TEMP_DIRECTORIES", "Scan size of %TEMP%, cache, and SoftwareDistribution", target="temp_directories", evidence_type=EvidenceType.FILE, dependencies=["t1"]),
            DiagnosticTask("t3", "CHECK_SHADOW_COPIES", "Query Volume Shadow Copy and System Restore storage", target="shadow_copies", evidence_type=EvidenceType.SYSTEM, dependencies=["t2"]),
            DiagnosticTask("t4", "ANALYZE", "Correlate storage usage and capacity constraints", target="storage_analysis", evidence_type=EvidenceType.SYSTEM, dependencies=["t3"]),
        ]

    def _plan_browser_diagnostics(self, problem: Problem) -> List[DiagnosticTask]:
        return [
            DiagnosticTask("t1", "CHECK_BROWSER_PROCESSES", "Inspect running browser instances and child threads", target="browser_processes", evidence_type=EvidenceType.PROCESS),
            DiagnosticTask("t2", "CHECK_BROWSER_EXTENSIONS", "Enumerate active extensions and plugins", target="browser_extensions", evidence_type=EvidenceType.BROWSER, dependencies=["t1"]),
            DiagnosticTask("t3", "CHECK_GPU_ACCELERATION", "Query hardware acceleration status and crash logs", target="browser_gpu", evidence_type=EvidenceType.BROWSER, dependencies=["t2"]),
            DiagnosticTask("t4", "ANALYZE", "Evaluate browser failure mode", target="browser_analysis", evidence_type=EvidenceType.SYSTEM, dependencies=["t3"]),
        ]

    def _plan_display_diagnostics(self, problem: Problem) -> List[DiagnosticTask]:
        return [
            DiagnosticTask("t1", "CHECK_DISPLAY_ADAPTER", "Query display adapter device status and error codes", target="display_adapter", evidence_type=EvidenceType.DEVICE),
            DiagnosticTask("t2", "CHECK_RESOLUTION_REFRESH", "Verify active desktop resolution and refresh rate", target="display_mode", evidence_type=EvidenceType.SYSTEM, dependencies=["t1"]),
            DiagnosticTask("t3", "CHECK_GPU_EVENTS", "Inspect graphics driver crash event logs", target="gpu_events", evidence_type=EvidenceType.SYSTEM, dependencies=["t2"]),
            DiagnosticTask("t4", "ANALYZE", "Evaluate display subsystem state", target="display_analysis", evidence_type=EvidenceType.SYSTEM, dependencies=["t3"]),
        ]

    def _plan_application_diagnostics(self, problem: Problem) -> List[DiagnosticTask]:
        return [
            DiagnosticTask("t1", "CHECK_APP_PROCESS", "Check if target application process is active or hung", target="app_processes", evidence_type=EvidenceType.PROCESS),
            DiagnosticTask("t2", "CHECK_EVENT_LOGS", "Query Application Event Log for Event ID 1000/1001 crashes", target="app_event_logs", evidence_type=EvidenceType.APPLICATION, dependencies=["t1"]),
            DiagnosticTask("t3", "CHECK_RUNTIMES", "Verify installed .NET and VC++ runtimes", target="app_runtimes", evidence_type=EvidenceType.APPLICATION, dependencies=["t2"]),
            DiagnosticTask("t4", "ANALYZE", "Correlate application crash signatures", target="app_analysis", evidence_type=EvidenceType.SYSTEM, dependencies=["t3"]),
        ]

    def _plan_security_diagnostics(self, problem: Problem) -> List[DiagnosticTask]:
        return [
            DiagnosticTask("t1", "CHECK_DEFENDER_STATUS", "Query Windows Defender real-time protection state", target="defender_status", evidence_type=EvidenceType.SERVICE),
            DiagnosticTask("t2", "CHECK_FIREWALL_PROFILES", "Inspect Windows Firewall profile rules", target="firewall_profiles", evidence_type=EvidenceType.SERVICE, dependencies=["t1"]),
            DiagnosticTask("t3", "CHECK_SECURITY_EVENTS", "Review recent security threat alerts", target="security_events", evidence_type=EvidenceType.SYSTEM, dependencies=["t2"]),
            DiagnosticTask("t4", "ANALYZE", "Assess system security posture", target="security_analysis", evidence_type=EvidenceType.SYSTEM, dependencies=["t3"]),
        ]

    def _plan_account_diagnostics(self, problem: Problem) -> List[DiagnosticTask]:
        return [
            DiagnosticTask("t1", "CHECK_ACCOUNT_STATUS", "Query user account status and lockout flag", target="user_account", evidence_type=EvidenceType.SYSTEM),
            DiagnosticTask("t2", "CHECK_PROFILE_HIVE", "Verify user profile registry hive and disk folder", target="user_profile", evidence_type=EvidenceType.REGISTRY, dependencies=["t1"]),
            DiagnosticTask("t3", "ANALYZE", "Analyze user account state", target="account_analysis", evidence_type=EvidenceType.SYSTEM, dependencies=["t2"]),
        ]

    def _plan_printer_diagnostics(self, problem: Problem) -> List[DiagnosticTask]:
        return [
            DiagnosticTask("t1", "CHECK_SPOOLER_SERVICE", "Verify Print Spooler (Spooler) service state", target="Spooler", evidence_type=EvidenceType.SERVICE),
            DiagnosticTask("t2", "CHECK_PRINT_QUEUE", "Query active print jobs and spooler folder files", target="print_queue", evidence_type=EvidenceType.DEVICE, dependencies=["t1"]),
            DiagnosticTask("t3", "CHECK_PRINTER_PORT", "Test printer device connectivity", target="printer_port", evidence_type=EvidenceType.DEVICE, dependencies=["t2"]),
            DiagnosticTask("t4", "ANALYZE", "Analyze print subsystem failures", target="printer_analysis", evidence_type=EvidenceType.SYSTEM, dependencies=["t3"]),
        ]

    def _plan_peripheral_diagnostics(self, problem: Problem) -> List[DiagnosticTask]:
        return [
            DiagnosticTask("t1", "CHECK_DEVICE_MANAGER", "Scan PNP device tree for hardware error codes", target="pnp_devices", evidence_type=EvidenceType.DEVICE),
            DiagnosticTask("t2", "CHECK_BLUETOOTH_STATE", "Query Bluetooth radio and bthserv service state", target="bluetooth_state", evidence_type=EvidenceType.DEVICE, dependencies=["t1"]),
            DiagnosticTask("t3", "ANALYZE", "Correlate peripheral device errors", target="peripheral_analysis", evidence_type=EvidenceType.SYSTEM, dependencies=["t2"]),
        ]

    def _plan_general_system_diagnostics(self, problem: Problem) -> List[DiagnosticTask]:
        return [
            DiagnosticTask("t1", "CHECK_SYSTEM_HEALTH", "Sample CPU, RAM, and disk utilization baseline", target="system_telemetry", evidence_type=EvidenceType.SYSTEM),
            DiagnosticTask("t2", "CHECK_CRITICAL_EVENTS", "Query System event log for recent critical errors", target="critical_events", evidence_type=EvidenceType.SYSTEM, dependencies=["t1"]),
            DiagnosticTask("t3", "ANALYZE", "Synthesize general diagnostic telemetry", target="general_analysis", evidence_type=EvidenceType.SYSTEM, dependencies=["t2"]),
        ]
