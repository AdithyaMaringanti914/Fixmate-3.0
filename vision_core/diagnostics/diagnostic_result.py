import time
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional

from vision_core.problem.problem_domain import ProblemDomain
from vision_core.problem.problem_model import Problem
from vision_core.problem.problem_analysis import ProblemAnalysis
from vision_core.problem.problem_solver import ProblemSolver
from vision_core.diagnostics.evidence_models import EvidenceType, Evidence, DiagnosticPlan
from vision_core.diagnostics.diagnostic_planner import DiagnosticPlanner
from vision_core.diagnostics.evidence_collector import EvidenceCollector

@dataclass
class DiagnosticResult:
    """
    Synthesized outcome of the Diagnostic Engine.
    Correlates collected empirical evidence against candidate hypotheses to isolate
    the root cause before any repair is planned or attempted.
    """
    problem_id: str
    domain: ProblemDomain
    evidence: List[Evidence] = field(default_factory=list)
    identified_root_causes: List[str] = field(default_factory=list)
    confirmed_hypotheses: List[str] = field(default_factory=list)
    refuted_hypotheses: List[str] = field(default_factory=list)
    unresolved_unknowns: List[str] = field(default_factory=list)
    can_proceed_to_repair: bool = False
    summary: str = ""
    confidence: float = 1.0
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "problem_id": self.problem_id,
            "domain": self.domain.value if isinstance(self.domain, ProblemDomain) else str(self.domain),
            "evidence": [e.to_dict() for e in self.evidence],
            "identified_root_causes": list(self.identified_root_causes),
            "confirmed_hypotheses": list(self.confirmed_hypotheses),
            "refuted_hypotheses": list(self.refuted_hypotheses),
            "unresolved_unknowns": list(self.unresolved_unknowns),
            "can_proceed_to_repair": self.can_proceed_to_repair,
            "summary": self.summary,
            "confidence": self.confidence,
            "created_at": self.created_at
        }

class DiagnosticEngine:
    """
    Orchestrator for the Complete Diagnostic Pipeline:
    Problem -> ProblemSolver -> DiagnosticPlanner -> EvidenceCollector -> DiagnosticResult
    """

    def __init__(self, solver: Optional[ProblemSolver] = None, planner: Optional[DiagnosticPlanner] = None, collector: Optional[EvidenceCollector] = None):
        self.solver = solver or ProblemSolver()
        self.planner = planner or DiagnosticPlanner()
        self.collector = collector or EvidenceCollector()

    def diagnose(self, problem: Problem) -> DiagnosticResult:
        """
        Executes end-to-end evidence collection and hypothesis evaluation.
        """
        # 1. Problem Solver Analysis
        analysis: ProblemAnalysis = self.solver.solve(problem)
        
        # 2. Plan Diagnostic Evidence Workflow
        plan: DiagnosticPlan = self.planner.plan(problem, analysis)
        
        # 3. Collect Empirical Evidence (Deterministic, No Vision)
        evidence_list: List[Evidence] = self.collector.collect(plan)
        
        # 4. Synthesize & Evaluate Hypotheses
        return self._synthesize_result(problem, analysis, plan, evidence_list)

    def _synthesize_result(self, problem: Problem, analysis: ProblemAnalysis, plan: DiagnosticPlan, evidence: List[Evidence]) -> DiagnosticResult:
        domain = problem.domain if isinstance(problem.domain, ProblemDomain) else ProblemDomain.from_string(str(problem.domain))
        
        confirmed_hypotheses: List[str] = []
        refuted_hypotheses: List[str] = []
        root_causes: List[str] = []
        unresolved: List[str] = []

        # Correlate evidence for Network Domain
        if domain == ProblemDomain.NETWORK:
            self._evaluate_network_evidence(evidence, analysis, confirmed_hypotheses, refuted_hypotheses, root_causes)
        elif domain == ProblemDomain.PERFORMANCE:
            self._evaluate_performance_evidence(evidence, analysis, confirmed_hypotheses, refuted_hypotheses, root_causes)
        elif domain == ProblemDomain.AUDIO:
            self._evaluate_audio_evidence(evidence, analysis, confirmed_hypotheses, refuted_hypotheses, root_causes)
        else:
            # General fallback evaluation
            if evidence:
                confirmed_hypotheses.append("Baseline system telemetry collected")
                root_causes.append("General system state requires targeted inspection")

        can_repair = len(root_causes) > 0 and len(confirmed_hypotheses) > 0
        summary = f"Diagnosis complete for {domain.value}. Found {len(root_causes)} potential root causes across {len(evidence)} evidence points."
        if root_causes:
            summary += f" Primary: {root_causes[0]}."

        return DiagnosticResult(
            problem_id=problem.problem_id,
            domain=domain,
            evidence=evidence,
            identified_root_causes=root_causes,
            confirmed_hypotheses=confirmed_hypotheses,
            refuted_hypotheses=refuted_hypotheses,
            unresolved_unknowns=unresolved,
            can_proceed_to_repair=can_repair,
            summary=summary,
            confidence=analysis.confidence
        )

    def _evaluate_network_evidence(self, evidence: List[Evidence], analysis: ProblemAnalysis, confirmed: List[str], refuted: List[str], root_causes: List[str]):
        has_active_adapter = False
        is_connected = False
        has_ipv4 = False
        gateway_reachable = False
        dns_working = False
        internet_reachable = False

        for ev in evidence:
            val = ev.value if isinstance(ev.value, dict) else {}
            if "has_active_adapter" in val:
                has_active_adapter = val["has_active_adapter"]
            if "is_connected" in val:
                is_connected = val["is_connected"]
            if "has_valid_ipv4" in val:
                has_ipv4 = val["has_valid_ipv4"]
            if "gateway_reachable" in val:
                gateway_reachable = val["gateway_reachable"]
            if "dns_working" in val:
                dns_working = val["dns_working"]
            if "internet_reachable" in val:
                internet_reachable = val["internet_reachable"]

        if not has_active_adapter:
            confirmed.append("Adapter disabled or disconnected")
            root_causes.append("Network adapter hardware interface is down")
        else:
            refuted.append("Adapter disabled or disconnected")

        if has_active_adapter and not is_connected:
            confirmed.append("Not connected to access point / physical cable unplugged")
            root_causes.append("Wi-Fi network connection disconnected")
        elif is_connected:
            refuted.append("Not connected to access point / physical cable unplugged")

        if is_connected and not has_ipv4:
            confirmed.append("DHCP failure / invalid IP address assignment")
            root_causes.append("No valid IPv4 address assigned by DHCP")
        elif has_ipv4:
            refuted.append("DHCP failure / invalid IP address assignment")

        if has_ipv4 and not gateway_reachable:
            confirmed.append("Default gateway unreachable or misconfigured")
            root_causes.append("Default gateway ping timeout")
        elif gateway_reachable:
            refuted.append("Default gateway unreachable or misconfigured")

        if gateway_reachable and not dns_working:
            confirmed.append("DNS server resolution failure")
            root_causes.append("DNS resolution failure")
        elif dns_working:
            refuted.append("DNS server resolution failure")

        if not root_causes and not internet_reachable:
            root_causes.append("WAN routing or remote ISP upstream failure")

    def _evaluate_performance_evidence(self, evidence: List[Evidence], analysis: ProblemAnalysis, confirmed: List[str], refuted: List[str], root_causes: List[str]):
        for ev in evidence:
            val = ev.value if isinstance(ev.value, dict) else {}
            if "cpu_percent" in val:
                if val.get("is_high", False):
                    confirmed.append("High CPU utilization by runaway background process")
                    root_causes.append(f"High CPU utilization: {val['cpu_percent']}%")
                else:
                    refuted.append("High CPU utilization by runaway background process")
            if "available_gb" in val and "percent" in val:
                if val["percent"] > 90.0:
                    confirmed.append("Memory exhaustion / excessive paging file thrashing")
                    root_causes.append(f"Memory exhaustion: {val['percent']}% used")
                else:
                    refuted.append("Memory exhaustion / excessive paging file thrashing")

    def _evaluate_audio_evidence(self, evidence: List[Evidence], analysis: ProblemAnalysis, confirmed: List[str], refuted: List[str], root_causes: List[str]):
        for ev in evidence:
            val = ev.value if isinstance(ev.value, dict) else {}
            if "service" in val and val.get("status") != "running":
                confirmed.append("Windows Audio Service (Audiosrv) stopped or hung")
                root_causes.append("Windows Audio Service is not running")
            elif "service" in val and val.get("status") == "running":
                refuted.append("Windows Audio Service (Audiosrv) stopped or hung")
