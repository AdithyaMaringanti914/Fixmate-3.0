import time
from enum import Enum
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional

from vision_core.problem.problem_domain import ProblemDomain
from vision_core.diagnostics.evidence_models import Evidence


class HypothesisStatus(Enum):
    UNTESTED = "UNTESTED"
    SUPPORTED = "SUPPORTED"
    WEAKENED = "WEAKENED"
    REJECTED = "REJECTED"
    CONFIRMED = "CONFIRMED"


@dataclass
class Hypothesis:
    """
    Testable explanation for a diagnosed symptom.
    Maintains empirical evidence trails and confidence scoring.
    """
    hypothesis_id: str
    domain: ProblemDomain
    cause: str
    required_test: str
    probability: float = 0.5
    status: HypothesisStatus = HypothesisStatus.UNTESTED
    supporting_evidence: List[Evidence] = field(default_factory=list)
    contradicting_evidence: List[Evidence] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "hypothesis_id": self.hypothesis_id,
            "domain": self.domain.value if isinstance(self.domain, ProblemDomain) else str(self.domain),
            "cause": self.cause,
            "required_test": self.required_test,
            "probability": self.probability,
            "status": self.status.value,
            "supporting_count": len(self.supporting_evidence),
            "contradicting_count": len(self.contradicting_evidence),
        }


class HypothesisEngine:
    """
    Hypothesis Management & Elimination Engine.
    Generates domain-specific hypotheses and evaluates empirical evidence
    to systematically eliminate or confirm candidate root causes.
    """

    # Domain Hypothesis Templates
    _HYPOTHESIS_TEMPLATES: Dict[ProblemDomain, List[Dict[str, Any]]] = {
        ProblemDomain.NETWORK: [
            {"cause": "WiFi adapter disabled or missing link", "required_test": "CHECK_ADAPTER", "prob": 0.3},
            {"cause": "Not connected to WiFi SSID or carrier disconnected", "required_test": "CHECK_CONNECTION", "prob": 0.4},
            {"cause": "DHCP / IP configuration failure (no valid IPv4)", "required_test": "CHECK_IP", "prob": 0.5},
            {"cause": "Default gateway unreachable", "required_test": "CHECK_GATEWAY", "prob": 0.5},
            {"cause": "DNS name resolution failure", "required_test": "CHECK_DNS", "prob": 0.6},
            {"cause": "External WAN internet routing unreachable", "required_test": "CHECK_INTERNET", "prob": 0.7},
        ],
        ProblemDomain.AUDIO: [
            {"cause": "Windows Audio Service (Audiosrv) stopped", "required_test": "CHECK_AUDIO_SERVICE", "prob": 0.4},
            {"cause": "Audio playback device muted or master volume zero", "required_test": "CHECK_VOLUME_LEVELS", "prob": 0.5},
            {"cause": "Audio driver missing or in device error state", "required_test": "CHECK_AUDIO_DRIVER", "prob": 0.3},
        ],
        ProblemDomain.PERFORMANCE: [
            {"cause": "High CPU utilization by runaway background process", "required_test": "CHECK_CPU_USAGE", "prob": 0.6},
            {"cause": "Physical memory exhaustion / paging commit limit", "required_test": "CHECK_RAM_USAGE", "prob": 0.5},
            {"cause": "Disk I/O saturation or disk queue bottleneck", "required_test": "CHECK_DISK_QUEUE", "prob": 0.4},
        ],
        ProblemDomain.BROWSER: [
            {"cause": "Browser process not running", "required_test": "CHECK_PROCESS_TABLE", "prob": 0.3},
            {"cause": "Target web URL failed to resolve or load", "required_test": "CHECK_DNS", "prob": 0.5},
            {"cause": "Network connectivity unavailable to browser", "required_test": "CHECK_INTERNET", "prob": 0.5},
        ],
        ProblemDomain.STORAGE: [
            {"cause": "System drive volume full (low free disk space)", "required_test": "CHECK_VOLUME_SPACE", "prob": 0.8},
        ]
    }

    def generate_hypotheses(self, domain: ProblemDomain, context_keywords: Optional[List[str]] = None) -> List[Hypothesis]:
        templates = self._HYPOTHESIS_TEMPLATES.get(domain, [
            {"cause": "General system telemetry anomaly", "required_test": "CHECK_PROCESS_TABLE", "prob": 0.5}
        ])

        hypotheses = []
        for i, t in enumerate(templates):
            hypo = Hypothesis(
                hypothesis_id=f"H{i+1}_{domain.name[:3]}",
                domain=domain,
                cause=t["cause"],
                required_test=t["required_test"],
                probability=t["prob"],
                status=HypothesisStatus.UNTESTED
            )
            hypotheses.append(hypo)

        return hypotheses

    def evaluate_evidence(self, hypotheses: List[Hypothesis], evidence_list: List[Evidence]) -> Dict[str, Any]:
        """
        Actively updates hypotheses against collected empirical evidence.
        Returns confirmed root causes, refuted hypotheses, and updated hypothesis list.
        """
        confirmed = []
        refuted = []

        for h in hypotheses:
            matching_ev = [e for e in evidence_list if e.evidence_type.name in h.required_test or h.required_test in e.source.upper()]

            for ev in matching_ev:
                val = ev.value if isinstance(ev.value, dict) else {}

                # ── Network Evaluation ──
                if h.required_test == "CHECK_ADAPTER":
                    has_up = val.get("has_active_adapter", True)
                    if not has_up:
                        h.status = HypothesisStatus.CONFIRMED
                        h.supporting_evidence.append(ev)
                        confirmed.append(h.cause)
                    else:
                        h.status = HypothesisStatus.REJECTED
                        h.contradicting_evidence.append(ev)
                        refuted.append(h.cause)

                elif h.required_test == "CHECK_CONNECTION":
                    is_conn = val.get("is_connected", True)
                    if not is_conn:
                        h.status = HypothesisStatus.CONFIRMED
                        h.supporting_evidence.append(ev)
                        confirmed.append(h.cause)
                    else:
                        h.status = HypothesisStatus.REJECTED
                        h.contradicting_evidence.append(ev)
                        refuted.append(h.cause)

                elif h.required_test == "CHECK_IP":
                    has_ip = val.get("has_valid_ipv4", True)
                    if not has_ip:
                        h.status = HypothesisStatus.CONFIRMED
                        h.supporting_evidence.append(ev)
                        confirmed.append(h.cause)
                    else:
                        h.status = HypothesisStatus.REJECTED
                        h.contradicting_evidence.append(ev)
                        refuted.append(h.cause)

                elif h.required_test == "CHECK_GATEWAY":
                    reachable = val.get("gateway_reachable", True)
                    if not reachable:
                        h.status = HypothesisStatus.CONFIRMED
                        h.supporting_evidence.append(ev)
                        confirmed.append(h.cause)
                    else:
                        h.status = HypothesisStatus.REJECTED
                        h.contradicting_evidence.append(ev)
                        refuted.append(h.cause)

                elif h.required_test == "CHECK_DNS":
                    dns_ok = val.get("dns_resolution_ok", True)
                    if not dns_ok:
                        h.status = HypothesisStatus.CONFIRMED
                        h.supporting_evidence.append(ev)
                        confirmed.append(h.cause)
                    else:
                        h.status = HypothesisStatus.REJECTED
                        h.contradicting_evidence.append(ev)
                        refuted.append(h.cause)

                elif h.required_test == "CHECK_INTERNET":
                    wan_ok = val.get("wan_reachable", True)
                    if not wan_ok:
                        h.status = HypothesisStatus.CONFIRMED
                        h.supporting_evidence.append(ev)
                        confirmed.append(h.cause)
                    else:
                        h.status = HypothesisStatus.REJECTED
                        h.contradicting_evidence.append(ev)
                        refuted.append(h.cause)

                # ── Performance Evaluation ──
                elif h.required_test == "CHECK_CPU_USAGE":
                    high_cpu = val.get("is_high", False)
                    if high_cpu:
                        h.status = HypothesisStatus.CONFIRMED
                        h.supporting_evidence.append(ev)
                        confirmed.append(h.cause)
                    else:
                        h.status = HypothesisStatus.REJECTED
                        h.contradicting_evidence.append(ev)
                        refuted.append(h.cause)

                elif h.required_test == "CHECK_RAM_USAGE":
                    mem_pct = val.get("percent", 0.0)
                    if mem_pct > 90.0:
                        h.status = HypothesisStatus.CONFIRMED
                        h.supporting_evidence.append(ev)
                        confirmed.append(h.cause)
                    else:
                        h.status = HypothesisStatus.REJECTED
                        h.contradicting_evidence.append(ev)
                        refuted.append(h.cause)

        return {
            "hypotheses": hypotheses,
            "confirmed_root_causes": list(set(confirmed)),
            "refuted_hypotheses": list(set(refuted)),
            "can_repair": len(confirmed) > 0
        }
