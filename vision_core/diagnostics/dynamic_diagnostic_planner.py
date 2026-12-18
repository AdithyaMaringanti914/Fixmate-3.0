import time
from typing import List, Optional, Any

from vision_core.problem.problem_domain import ProblemDomain
from vision_core.problem.problem_model import Problem
from vision_core.problem.hypothesis_engine import Hypothesis, HypothesisStatus
from vision_core.diagnostics.evidence_models import EvidenceType, DiagnosticTask, DiagnosticPlan
from vision_core.memory.world_state import WorldState


class DynamicDiagnosticPlanner:
    """
    Dynamic Diagnostic Planner.
    Constructs non-destructive evidence gathering workflows tailored to the active
    Problem, current WorldState, and candidate Hypotheses.
    
    INVARIANTS:
    1. Never hardcodes a fixed template when WorldState already proves a condition.
    2. Every node in the DiagnosticPlan is an observation or analysis probe.
    3. Never directly outputs a repair action.
    """

    def plan(
        self,
        problem: Problem,
        world_state: Optional[WorldState] = None,
        hypotheses: Optional[List[Hypothesis]] = None
    ) -> DiagnosticPlan:
        domain = problem.domain if isinstance(problem.domain, ProblemDomain) else ProblemDomain.from_string(str(problem.domain))
        plan_id = f"dyn_diag_{int(time.time()*1000)}"

        # If hypotheses are provided, filter diagnostic tasks to address untested hypotheses
        active_tests = set()
        if hypotheses:
            for h in hypotheses:
                if h.status in (HypothesisStatus.UNTESTED, HypothesisStatus.SUPPORTED):
                    active_tests.add(h.required_test)

        tasks: List[DiagnosticTask] = []
        prev_id: Optional[str] = None

        def add_task(t_type: str, desc: str, target: str, ev_type: EvidenceType):
            nonlocal prev_id
            t_id = f"dt_{len(tasks) + 1}"
            deps = [prev_id] if prev_id else []
            task = DiagnosticTask(
                task_id=t_id,
                task_type=t_type,
                description=desc,
                target=target,
                evidence_type=ev_type,
                dependencies=deps
            )
            tasks.append(task)
            prev_id = t_id

        # ── Network Domain ───────────────────────────────────────────────
        if domain == ProblemDomain.NETWORK:
            # Check WorldState: if we already observed an active adapter, we can streamline
            has_known_up_adapter = False
            if world_state and getattr(world_state, "network_adapters", None):
                has_known_up_adapter = any(
                    v.get("is_up") for v in world_state.network_adapters.values() if isinstance(v, dict)
                )

            if not has_known_up_adapter or not active_tests or "CHECK_ADAPTER" in active_tests:
                add_task("CHECK_ADAPTER", "Verify network adapter link state", "network_adapters", EvidenceType.NETWORK)

            if not active_tests or "CHECK_CONNECTION" in active_tests:
                add_task("CHECK_CONNECTION", "Verify carrier connection to WiFi or Ethernet", "connection_carrier", EvidenceType.NETWORK)

            if not active_tests or "CHECK_IP" in active_tests:
                add_task("CHECK_IP", "Query IPv4 configuration and DHCP status", "ip_configuration", EvidenceType.NETWORK)

            if not active_tests or "CHECK_GATEWAY" in active_tests:
                add_task("CHECK_GATEWAY", "Test default gateway reachability", "default_gateway", EvidenceType.NETWORK)

            if not active_tests or "CHECK_DNS" in active_tests:
                add_task("CHECK_DNS", "Test DNS server reachability and name resolution", "dns_servers", EvidenceType.NETWORK)

            if not active_tests or "CHECK_INTERNET" in active_tests:
                add_task("CHECK_INTERNET", "Test external WAN internet connectivity", "wan_reachability", EvidenceType.NETWORK)

        # ── Audio Domain ─────────────────────────────────────────────────
        elif domain == ProblemDomain.AUDIO:
            if not active_tests or "CHECK_AUDIO_SERVICE" in active_tests:
                add_task("CHECK_AUDIO_SERVICE", "Verify Windows Audio Service state", "Audiosrv", EvidenceType.SERVICE)
            if not active_tests or "CHECK_VOLUME_LEVELS" in active_tests:
                add_task("CHECK_VOLUME_LEVELS", "Inspect master volume and endpoint mute state", "volume_levels", EvidenceType.SYSTEM)
            if not active_tests or "CHECK_AUDIO_DRIVER" in active_tests:
                add_task("CHECK_AUDIO_DRIVER", "Verify audio driver state in device manager", "audio_drivers", EvidenceType.DEVICE)

        # ── Performance Domain ───────────────────────────────────────────
        elif domain == ProblemDomain.PERFORMANCE:
            if not active_tests or "CHECK_CPU_USAGE" in active_tests:
                add_task("CHECK_CPU_USAGE", "Sample CPU utilization across cores", "cpu_utilization", EvidenceType.SYSTEM)
            if not active_tests or "CHECK_PROCESS_TABLE" in active_tests:
                add_task("CHECK_PROCESS_TABLE", "Sample top resource-consuming processes", "process_table", EvidenceType.PROCESS)
            if not active_tests or "CHECK_RAM_USAGE" in active_tests:
                add_task("CHECK_RAM_USAGE", "Inspect physical RAM available and commit limit", "memory_metrics", EvidenceType.SYSTEM)
            if not active_tests or "CHECK_DISK_QUEUE" in active_tests:
                add_task("CHECK_DISK_QUEUE", "Assess disk queue length and active transfer bandwidth", "disk_io", EvidenceType.SYSTEM)

        # ── Browser Domain ───────────────────────────────────────────────
        elif domain == ProblemDomain.BROWSER:
            add_task("CHECK_PROCESS_TABLE", "Inspect active browser process health", "browser_process", EvidenceType.PROCESS)
            add_task("CHECK_DNS", "Verify DNS resolution for target web domain", "dns_servers", EvidenceType.NETWORK)
            add_task("CHECK_INTERNET", "Verify HTTP internet reachability", "wan_reachability", EvidenceType.NETWORK)

        # ── Storage Domain ───────────────────────────────────────────────
        elif domain == ProblemDomain.STORAGE:
            add_task("CHECK_VOLUME_SPACE", "Query volume free space and capacity for all drives", "drive_volumes", EvidenceType.FILE)

        # ── General Fallback ─────────────────────────────────────────────
        else:
            add_task("CHECK_PROCESS_TABLE", "Sample running processes and CPU usage", "process_table", EvidenceType.PROCESS)

        # Synthesis Node
        add_task("ANALYZE", f"Correlate empirical findings for {domain.value} domain", "diagnostic_analysis", EvidenceType.SYSTEM)

        return DiagnosticPlan(
            plan_id=plan_id,
            problem_id=problem.problem_id,
            domain=domain,
            tasks=tasks,
            strategy=f"Dynamic diagnostic pipeline tailored to {domain.value} hypotheses and active environment."
        )
