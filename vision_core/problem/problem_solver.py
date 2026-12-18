import json
import logging
from typing import Optional, List, Dict, Any

from .problem_domain import ProblemDomain
from .problem_context import ProblemContext, UserClaim, ObservedFact
from .problem_model import Problem
from .problem_analysis import ProblemAnalysis

logger = logging.getLogger("ProblemSolver")

class ProblemSolver:
    """
    Diagnostic Problem Solver Engine.
    
    Receives a Problem and produces a structured ProblemAnalysis detailing
    candidate causes (hypotheses), required evidence, and recommended diagnostic
    strategies.
    
    Invariants:
    1. Does NOT execute repairs or system modifications.
    2. Does NOT use Vision for system diagnosis.
    3. Does NOT invent evidence (candidate causes are hypotheses, not facts).
    4. Derived known_information reflects only verified observations.
    """

    _DOMAIN_KNOWLEDGE_BASE: Dict[ProblemDomain, Dict[str, Any]] = {
        ProblemDomain.NETWORK: {
            "candidate_causes": [
                "Adapter disabled or disconnected",
                "Not connected to access point / physical cable unplugged",
                "DHCP failure / invalid IP address assignment",
                "Default gateway unreachable or misconfigured",
                "DNS server resolution failure",
                "Network adapter driver fault or corrupted stack",
                "Wi-Fi authentication or security handshake failure",
                "VPN or proxy network routing conflict"
            ],
            "required_evidence": [
                "Adapter link state and hardware status",
                "Connection state and SSID / Ethernet carrier",
                "IPv4 / IPv6 configuration and subnet mask",
                "Default gateway ping and reachability",
                "DNS server reachability and hostname resolution",
                "Public internet routing and WAN reachability"
            ],
            "strategy": "Stepwise network stack triage: verify physical link -> DHCP IP allocation -> local gateway ping -> DNS lookup -> external WAN reachability.",
            "risk": "LOW"
        },
        ProblemDomain.AUDIO: {
            "candidate_causes": [
                "Audio endpoint muted or volume set to zero",
                "Windows Audio Service (Audiosrv) stopped or hung",
                "Default playback device assigned to wrong output",
                "Audio driver missing, outdated, or in error state",
                "Exclusive audio mode held by another application"
            ],
            "required_evidence": [
                "Master volume and endpoint mute state",
                "Audiosrv and AudioEndpointBuilder service status",
                "Default active audio playback endpoint",
                "Audio device driver status in Device Manager"
            ],
            "strategy": "Inspect Windows Audio service state -> query active audio endpoint and volume levels -> verify driver device manager status.",
            "risk": "LOW"
        },
        ProblemDomain.PERFORMANCE: {
            "candidate_causes": [
                "High CPU utilization by runaway background process",
                "Memory exhaustion / excessive paging file thrashing",
                "Disk I/O saturation (100% active time)",
                "Thermal throttling / CPU power limit throttling",
                "Excessive startup applications or scheduled background tasks"
            ],
            "required_evidence": [
                "Top process CPU and memory utilization table",
                "Available physical RAM and commit limit",
                "Disk queue length and active read/write transfer rates",
                "System thermal metrics and power management profile"
            ],
            "strategy": "Collect top process resource consumption -> assess memory committed bytes -> evaluate disk queue length.",
            "risk": "LOW"
        },
        ProblemDomain.BROWSER: {
            "candidate_causes": [
                "Corrupted browser profile, cache, or storage database",
                "Faulty or conflicting browser extension",
                "GPU hardware acceleration crash or instability",
                "Out-of-memory tab limit reached",
                "Proxy or SSL/TLS certificate configuration mismatch"
            ],
            "required_evidence": [
                "Browser process status and error logs",
                "Active extensions and add-ons list",
                "Hardware acceleration graphics configuration",
                "Profile directory read/write integrity"
            ],
            "strategy": "Analyze browser process health -> test isolated safe profile without extensions -> inspect GPU acceleration state.",
            "risk": "LOW"
        },
        ProblemDomain.STORAGE: {
            "candidate_causes": [
                "Accumulation of temporary files (%TEMP%, cache, logs)",
                "Large downloads or orphaned installer packages",
                "Windows Update download cache (SoftwareDistribution)",
                "System Restore points or shadow copies consuming volume allocation",
                "Pagefile or hiberfil.sys dynamic expansion"
            ],
            "required_evidence": [
                "Volume capacity and free space percentage across all drives",
                "Directory size breakdown for known cache and temp locations",
                "System Restore and Volume Shadow Copy allocation"
            ],
            "strategy": "Query drive volume capacities -> inspect known large directories -> check Shadow Copy allocations.",
            "risk": "MODERATE"
        },
        ProblemDomain.DISPLAY: {
            "candidate_causes": [
                "Display adapter driver crash or outdated graphics driver",
                "Unsupported resolution or refresh rate setting",
                "Display cable or hardware port connectivity issue",
                "GPU thermal throttling or hardware fault"
            ],
            "required_evidence": [
                "Display adapter device status in Device Manager",
                "Current desktop resolution and refresh rate",
                "Graphics driver version and GPU error events"
            ],
            "strategy": "Query display adapter status -> verify monitor EDID and refresh rate -> inspect display event logs.",
            "risk": "LOW"
        },
        ProblemDomain.APPLICATION: {
            "candidate_causes": [
                "Missing runtime prerequisite (.NET, VC++ Redistributable)",
                "Corrupted application configuration or user data store",
                "Insufficient NTFS user permissions",
                "Security software / Antivirus execution block"
            ],
            "required_evidence": [
                "Application crash event log (Event ID 1000 / 1001)",
                "Process exit code and termination signal",
                "Installed runtime versions"
            ],
            "strategy": "Inspect Windows Application Event Log -> check required runtimes -> verify file permissions.",
            "risk": "LOW"
        },
        ProblemDomain.FILE_SYSTEM: {
            "candidate_causes": [
                "File lock held by active background process",
                "Corrupted NTFS file metadata or volume dirty bit",
                "Insufficient Access Control List (ACL) permissions",
                "Exceeded maximum file path length (MAX_PATH)"
            ],
            "required_evidence": [
                "Active file handles and locking process ID",
                "Volume dirty bit and file system integrity status",
                "Effective NTFS file and directory permissions"
            ],
            "strategy": "Check file lock holders -> inspect NTFS permissions -> evaluate path validity.",
            "risk": "MODERATE"
        },
        ProblemDomain.SECURITY: {
            "candidate_causes": [
                "Malicious process or unwanted persistence mechanism active",
                "Windows Defender real-time protection disabled",
                "Firewall profile inactive or misconfigured",
                "Outdated antivirus signatures or definitions"
            ],
            "required_evidence": [
                "Windows Defender real-time protection status",
                "Active Windows Firewall profile rules",
                "Recent security threat alerts and event logs"
            ],
            "strategy": "Inspect Defender real-time protection status -> check Firewall profile -> review security event log.",
            "risk": "HIGH"
        },
        ProblemDomain.ACCOUNT: {
            "candidate_causes": [
                "User account locked out due to failed attempts",
                "Expired or desynchronized cached credentials",
                "Corrupted user profile registry hive (NTUSER.DAT)"
            ],
            "required_evidence": [
                "User account status and lockout flag",
                "Profile directory path and registry hive mount state"
            ],
            "strategy": "Query local user account status -> check profile registry key.",
            "risk": "MODERATE"
        },
        ProblemDomain.PRINTER: {
            "candidate_causes": [
                "Print Spooler service (Spooler) stopped or unresponsive",
                "Corrupted print job stuck in spooler directory",
                "Printer offline, disconnected, or IP port changed"
            ],
            "required_evidence": [
                "Print Spooler service status",
                "Queue document count and spooler directory contents",
                "Printer device port connectivity"
            ],
            "strategy": "Inspect Spooler service status -> inspect spooler directory -> query printer status.",
            "risk": "LOW"
        },
        ProblemDomain.PERIPHERAL: {
            "candidate_causes": [
                "USB root hub power management selective suspend",
                "Device Manager hardware error code (Code 10, 43)",
                "Bluetooth radio disabled or pairing dropped"
            ],
            "required_evidence": [
                "Device Manager PNP device status and error code",
                "Bluetooth radio state and service status"
            ],
            "strategy": "Scan PNP hardware tree -> check driver error codes.",
            "risk": "LOW"
        },
        ProblemDomain.SYSTEM: {
            "candidate_causes": [
                "Corrupted Windows system component store or system files",
                "Failed or partially installed Windows Update",
                "Driver BugCheck / BSOD crash dump"
            ],
            "required_evidence": [
                "Crash dump / Minidump analysis files",
                "SFC / DISM component store health",
                "System event log critical BugCheck entries"
            ],
            "strategy": "Inspect system event logs for BugCheck codes -> evaluate component store integrity.",
            "risk": "MODERATE"
        },
        ProblemDomain.UNKNOWN: {
            "candidate_causes": [
                "Unclassified system or application anomaly",
                "Intermittent operating system irregularity"
            ],
            "required_evidence": [
                "General OS health telemetry (CPU, RAM, Disk, Network)",
                "System and Application Event Log summary"
            ],
            "strategy": "Perform baseline OS health inspection across CPU, memory, disk, network, and event logs.",
            "risk": "LOW"
        }
    }

    def __init__(self, provider: Any = None):
        self._provider = provider

    @property
    def provider(self):
        if self._provider is not None:
            return self._provider
        try:
            from providers.factory import ProviderFactory
            return ProviderFactory.create()
        except Exception:
            return None

    def solve(self, problem: Problem) -> ProblemAnalysis:
        """
        Processes a Problem and generates structured ProblemAnalysis without executing repairs.
        """
        domain = problem.domain if isinstance(problem.domain, ProblemDomain) else ProblemDomain.from_string(str(problem.domain))
        kb_entry = self._DOMAIN_KNOWLEDGE_BASE.get(domain, self._DOMAIN_KNOWLEDGE_BASE[ProblemDomain.UNKNOWN])

        # 1. Epistemic Separation: Only verified facts and verified claims qualify as known information
        known_info = []
        for fact in problem.observed_facts:
            known_info.append(f"Observed: {fact.observation}")
        for claim in problem.user_claims:
            if getattr(claim, "is_verified", False):
                known_info.append(f"Verified Claim: {claim.statement}")

        # 2. Symptoms: Capture user-reported symptoms
        symptoms = list(problem.symptoms)
        if not symptoms and problem.raw_statement:
            symptoms = [problem.raw_statement]

        # 3. Unknown Information: What the diagnostic engine must discover
        unknown_info = list(problem.unknown_information)
        if not unknown_info:
            unknown_info = list(kb_entry["required_evidence"])

        # 4. Candidate Causes (Hypotheses) & Required Evidence from KB baseline
        candidate_causes = list(kb_entry["candidate_causes"])
        required_evidence = list(kb_entry["required_evidence"])
        strategy = kb_entry["strategy"]
        risk = kb_entry.get("risk", problem.risk_level or "LOW")
        confidence = problem.confidence if domain != ProblemDomain.UNKNOWN else 0.5

        # 5. OpenAPI / LLM step derivation & hypothesis enrichment
        provider = self.provider
        if provider is not None:
            try:
                enriched = self._query_openapi_diagnostic_steps(problem, domain, symptoms)
                if enriched:
                    if enriched.get("candidate_causes"):
                        # Prepend or merge LLM hypotheses without removing KB foundations
                        for cause in enriched["candidate_causes"]:
                            if cause not in candidate_causes:
                                candidate_causes.append(cause)
                    if enriched.get("required_evidence"):
                        for ev in enriched["required_evidence"]:
                            if ev not in required_evidence:
                                required_evidence.append(ev)
                    if enriched.get("recommended_diagnostic_strategy"):
                        strategy = enriched["recommended_diagnostic_strategy"]
            except Exception as e:
                logger.warning(f"OpenAPI diagnostic enrichment fallback: {e}")

        return ProblemAnalysis(
            domain=domain,
            symptoms=symptoms,
            known_information=known_info,
            unknown_information=unknown_info,
            candidate_causes=candidate_causes,
            required_evidence=required_evidence,
            risk=risk,
            recommended_diagnostic_strategy=strategy,
            confidence=confidence
        )

    def _query_openapi_diagnostic_steps(self, problem: Problem, domain: ProblemDomain, symptoms: List[str]) -> Optional[Dict[str, Any]]:
        """
        Uses OpenAPI / LLM provider to derive contextual diagnostic steps and candidate causes.
        """
        prompt = (
            f"You are a Senior OS Diagnostics Architect.\n"
            f"Analyze this computer problem statement and return a strictly valid JSON object.\n"
            f"Problem Statement: '{problem.raw_statement}'\n"
            f"Domain: {domain.value}\n"
            f"Symptoms: {', '.join(symptoms)}\n\n"
            f"Return JSON schema:\n"
            f"{{\n"
            f'  "candidate_causes": ["hypothesis 1", "hypothesis 2", "hypothesis 3"],\n'
            f'  "required_evidence": ["evidence item 1", "evidence item 2"],\n'
            f'  "recommended_diagnostic_strategy": "clear stepwise diagnostic triage plan"\n'
            f"}}\n"
            f"Do not include any markdown formatting or commentary outside JSON."
        )

        response_text = ""
        if hasattr(self.provider, "plan"):
            response_text = self.provider.plan(prompt)
        elif hasattr(self.provider, "chat"):
            response_text = self.provider.chat([{"role": "user", "content": prompt}])

        if not response_text:
            return None

        # Clean JSON markdown fences
        clean_json = response_text.strip()
        if clean_json.startswith("```json"):
            clean_json = clean_json[7:]
        if clean_json.startswith("```"):
            clean_json = clean_json[3:]
        if clean_json.endswith("```"):
            clean_json = clean_json[:-3]
        clean_json = clean_json.strip()

        try:
            data = json.loads(clean_json)
            if isinstance(data, dict):
                return data
        except Exception:
            return None

        return None
