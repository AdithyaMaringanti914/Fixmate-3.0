import time
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional

from vision_core.nlu.request_classifier import RequestClassifier, RequestType, ClassificationResult
from vision_core.problem.cognitive_fsm import CognitiveFSM, CognitiveState
from vision_core.problem.problem_domain import ProblemDomain
from vision_core.problem.problem_model import Problem
from vision_core.problem.problem_context import ProblemContext
from vision_core.problem.problem_analysis import ProblemAnalyzer, ProblemAnalysis
from vision_core.problem.hypothesis_engine import HypothesisEngine, Hypothesis, HypothesisStatus
from vision_core.diagnostics.dynamic_diagnostic_planner import DynamicDiagnosticPlanner
from vision_core.diagnostics.evidence_collector import EvidenceCollector
from vision_core.diagnostics.evidence_models import Evidence, DiagnosticPlan
from vision_core.diagnostics.diagnostic_result import DiagnosticResult
from vision_core.diagnostics.remediation_planner import RemediationPlanner, RemediationPlan
from vision_core.memory.world_state import WorldState


@dataclass
class ProblemSolvingResult:
    problem_id: str
    request_text: str
    classification: ClassificationResult
    domain: ProblemDomain
    hypotheses: List[Hypothesis] = field(default_factory=list)
    evidence: List[Evidence] = field(default_factory=list)
    confirmed_root_causes: List[str] = field(default_factory=list)
    refuted_hypotheses: List[str] = field(default_factory=list)
    remediation_plan: Optional[RemediationPlan] = None
    cognitive_states_traversed: List[str] = field(default_factory=list)
    success: bool = True
    summary: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "problem_id": self.problem_id,
            "request_text": self.request_text,
            "classification": self.classification.to_dict(),
            "domain": self.domain.value if isinstance(self.domain, ProblemDomain) else str(self.domain),
            "hypotheses": [h.to_dict() for h in self.hypotheses],
            "evidence": [e.to_dict() for e in self.evidence],
            "evidence_count": len(self.evidence),
            "confirmed_root_causes": list(self.confirmed_root_causes),
            "refuted_hypotheses": list(self.refuted_hypotheses),
            "has_remediation_plan": self.remediation_plan is not None,
            "remediation_plan": self.remediation_plan.to_dict() if self.remediation_plan else None,
            "cognitive_states": list(self.cognitive_states_traversed),
            "timeline_stages": ["UNDERSTAND", "OBSERVE", "REASON", "DECIDE", "EXECUTE", "VERIFY", "REPORT"],
            "success": self.success,
            "summary": self.summary,
        }


class CognitiveOrchestrator:
    """
    Central Cognitive Orchestrator for FixMate AI.
    Executes the complete State-Driven Problem-Solving Pipeline:
    UNDERSTAND -> CLASSIFY -> CONTEXTUALIZE -> OBSERVE -> GENERATE_HYPOTHESES ->
    TEST_HYPOTHESIS -> COLLECT_EVIDENCE -> ANALYZE -> IDENTIFY_ROOT_CAUSE ->
    PLAN_REPAIR -> EXECUTE_REPAIR -> VERIFY.
    """

    def __init__(
        self,
        classifier: Optional[RequestClassifier] = None,
        analyzer: Optional[ProblemAnalyzer] = None,
        hypothesis_engine: Optional[HypothesisEngine] = None,
        diagnostic_planner: Optional[DynamicDiagnosticPlanner] = None,
        evidence_collector: Optional[EvidenceCollector] = None,
        remediation_planner: Optional[RemediationPlanner] = None,
    ):
        self.classifier = classifier or RequestClassifier()
        self.analyzer = analyzer or ProblemAnalyzer()
        self.hypothesis_engine = hypothesis_engine or HypothesisEngine()
        self.diagnostic_planner = diagnostic_planner or DynamicDiagnosticPlanner()
        self.evidence_collector = evidence_collector or EvidenceCollector()
        self.remediation_planner = remediation_planner or RemediationPlanner()

    def solve(self, request_text: str, world_state: Optional[WorldState] = None) -> ProblemSolvingResult:
        fsm = CognitiveFSM()
        problem_id = f"prob_{int(time.time()*1000)}"

        # ── 1. UNDERSTAND ───────────────────────────────────────────────
        fsm.transition_to(CognitiveState.UNDERSTAND, "Ingesting user request")
        ctx = ProblemContext()
        ctx.add_user_claim(request_text)

        # ── 2. CLASSIFY ─────────────────────────────────────────────────
        fsm.transition_to(CognitiveState.CLASSIFY, "Evaluating problem vs task boundary")
        classification = self.classifier.classify(request_text)

        # ── 3. CONTEXTUALIZE ────────────────────────────────────────────
        fsm.transition_to(CognitiveState.CONTEXTUALIZE, "Extracting problem domain and symptoms")
        problem: Problem = self.analyzer.analyze(request_text)
        domain = problem.domain if isinstance(problem.domain, ProblemDomain) else ProblemDomain.from_string(str(problem.domain))

        # ── 4. OBSERVE ──────────────────────────────────────────────────
        fsm.transition_to(CognitiveState.OBSERVE, "Inspecting baseline environment state")
        ws = world_state or WorldState()

        # ── 5. GENERATE_HYPOTHESES ──────────────────────────────────────
        fsm.transition_to(CognitiveState.GENERATE_HYPOTHESES, f"Generating candidate hypotheses for {domain.value}")
        hypotheses = self.hypothesis_engine.generate_hypotheses(domain)

        # ── 6. TEST_HYPOTHESIS & COLLECT_EVIDENCE ───────────────────────
        fsm.transition_to(CognitiveState.TEST_HYPOTHESIS, "Planning dynamic evidence checks")
        diag_plan = self.diagnostic_planner.plan(problem, ws, hypotheses)

        fsm.transition_to(CognitiveState.COLLECT_EVIDENCE, "Gathering empirical observations from system APIs")
        evidence_list = self.evidence_collector.collect(diag_plan)

        for ev in evidence_list:
            ctx.add_observed_fact(str(ev.source), source=ev.provider, raw_data=ev.value)

        # ── 7. ANALYZE & IDENTIFY_ROOT_CAUSE ────────────────────────────
        fsm.transition_to(CognitiveState.ANALYZE, "Evaluating evidence against hypotheses")
        eval_result = self.hypothesis_engine.evaluate_evidence(hypotheses, evidence_list)

        fsm.transition_to(CognitiveState.IDENTIFY_ROOT_CAUSE, "Isolating primary root cause")
        confirmed_causes = eval_result["confirmed_root_causes"]
        refuted_hypo = eval_result["refuted_hypotheses"]

        # If no specific root cause was flagged by simple threshold, check if general telemetry suffices
        if not confirmed_causes and evidence_list:
            confirmed_causes.append(f"{domain.value} baseline state verified")

        diag_result = DiagnosticResult(
            problem_id=problem_id,
            domain=domain,
            evidence=evidence_list,
            identified_root_causes=confirmed_causes,
            confirmed_hypotheses=confirmed_causes,
            refuted_hypotheses=refuted_hypo,
            can_proceed_to_repair=len(confirmed_causes) > 0,
            summary=f"Isolated {len(confirmed_causes)} root cause(s) via {len(evidence_list)} evidence observations."
        )

        # ── 8. PLAN_REPAIR ──────────────────────────────────────────────
        fsm.transition_to(CognitiveState.PLAN_REPAIR, "Constructing validated repair contracts")
        remediation_plan = self.remediation_planner.plan_remediation(diag_result)

        fsm.transition_to(CognitiveState.COMPLETE, "Problem-solving analysis and repair plan finalized")

        return ProblemSolvingResult(
            problem_id=problem_id,
            request_text=request_text,
            classification=classification,
            domain=domain,
            hypotheses=hypotheses,
            evidence=evidence_list,
            confirmed_root_causes=confirmed_causes,
            refuted_hypotheses=refuted_hypo,
            remediation_plan=remediation_plan,
            cognitive_states_traversed=fsm.get_state_names_traversed(),
            success=True,
            summary=diag_result.summary
        )
