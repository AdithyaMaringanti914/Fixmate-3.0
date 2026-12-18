import time
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional

from vision_core.models.types import DAG, TaskNode, SemanticAction, ExecutionContract
from vision_core.diagnostics.diagnostic_result import DiagnosticResult
from vision_core.problem.problem_domain import ProblemDomain


@dataclass
class AtomicRemediationSpec:
    """Predefined, reviewed atomic remediation capability specification."""
    spec_id: str
    goal: str
    capability: str
    command: str
    safe_args: List[str]
    preconditions: Dict[str, Any]
    expected_postconditions: Dict[str, Any]
    success_criteria: List[str]
    timeout: float
    risk: str
    verification_method: str
    verification_spec: Dict[str, Any]
    failure_policy: str = "ABORT_ON_FAIL"
    requires_approval: bool = False


# Strictly reviewed catalog of atomic remediation templates (no shell=True, no && chaining)
_PREDEFINED_REMEDIATION_SPECS: Dict[str, List[AtomicRemediationSpec]] = {
    "dns": [
        AtomicRemediationSpec(
            spec_id="flush_dns_cache",
            goal="Flush DNS resolver cache",
            capability="ExecuteSystemCommand",
            command="ipconfig /flushdns",
            safe_args=["ipconfig", "/flushdns"],
            preconditions={"dns_resolution_failed": True},
            expected_postconditions={"dns_cache_flushed": True, "dns_resolved": True},
            success_criteria=["DNS cache flushed"],
            timeout=10.0,
            risk="LOW",
            verification_method="CHECK_DNS",
            verification_spec={"type": "CHECK_DNS", "dns_host": "google.com", "transient": True},
            failure_policy="ABORT_ON_FAIL",
            requires_approval=False,
        ),
        AtomicRemediationSpec(
            spec_id="reset_tcp_ip_stack",
            goal="Reset TCP/IP network stack",
            capability="ExecuteSystemCommand",
            command="netsh int ip reset",
            safe_args=["netsh", "int", "ip", "reset"],
            preconditions={"dns_cache_flushed": True},
            expected_postconditions={"ip_stack_reset": True, "dns_resolved": True},
            success_criteria=["TCP/IP stack reset completed", "DNS resolution functional"],
            timeout=15.0,
            risk="MODERATE",
            verification_method="CHECK_DNS",
            verification_spec={"type": "CHECK_DNS", "dns_host": "google.com"},
            failure_policy="ABORT_ON_FAIL",
            requires_approval=True,
        ),
    ],
    "adapter_disabled": [
        AtomicRemediationSpec(
            spec_id="enable_wifi_adapter",
            goal="Enable network adapter interface",
            capability="ExecuteSystemCommand",
            command='netsh interface set interface name="Wi-Fi" admin=enabled',
            safe_args=["netsh", "interface", "set", "interface", "name=Wi-Fi", "admin=enabled"],
            preconditions={"adapter_status": "DOWN"},
            expected_postconditions={"adapter_status": "UP"},
            success_criteria=["Network adapter link is active"],
            timeout=10.0,
            risk="LOW",
            verification_method="CHECK_ADAPTER",
            verification_spec={"type": "CHECK_ADAPTER", "adapter": "Wi-Fi", "expected_up": True},
            failure_policy="ABORT_ON_FAIL",
            requires_approval=False,
        ),
    ],
    "audio_service": [
        AtomicRemediationSpec(
            spec_id="start_audio_service",
            goal="Start Windows Audio service (Audiosrv)",
            capability="ExecuteSystemCommand",
            command="net start Audiosrv",
            safe_args=["net", "start", "audiosrv"],
            preconditions={"service_status": "STOPPED"},
            expected_postconditions={"service_status": "RUNNING"},
            success_criteria=["Audiosrv service is running"],
            timeout=10.0,
            risk="LOW",
            verification_method="SERVICE_STATUS",
            verification_spec={"type": "SERVICE_STATUS", "service": "Audiosrv", "expected_status": "RUNNING"},
            failure_policy="ABORT_ON_FAIL",
            requires_approval=False,
        ),
    ],
    "network_stack": [
        AtomicRemediationSpec(
            spec_id="reset_winsock_catalog",
            goal="Reset Windows Winsock catalog",
            capability="ExecuteSystemCommand",
            command="netsh winsock reset",
            safe_args=["netsh", "winsock", "reset"],
            preconditions={"network_stack_degraded": True},
            expected_postconditions={"winsock_reset": True},
            success_criteria=["Winsock catalog reset"],
            timeout=15.0,
            risk="MODERATE",
            verification_method="CHECK_ADAPTER",
            verification_spec={"type": "CHECK_ADAPTER", "expected_up": True},
            failure_policy="ABORT_ON_FAIL",
            requires_approval=True,
        ),
        AtomicRemediationSpec(
            spec_id="renew_dhcp_lease",
            goal="Renew DHCP IPv4 address lease",
            capability="ExecuteSystemCommand",
            command="ipconfig /renew",
            safe_args=["ipconfig", "/renew"],
            preconditions={"winsock_reset": True},
            expected_postconditions={"internet_connectivity": True, "valid_ip_lease": True},
            success_criteria=["Local gateway reachable", "Valid IP lease acquired"],
            timeout=20.0,
            risk="LOW",
            verification_method="CHECK_INTERNET",
            verification_spec={"type": "CHECK_DNS", "dns_host": "google.com"},
            failure_policy="ABORT_ON_FAIL",
            requires_approval=False,
        ),
    ],
    "storage_cleanup": [
        AtomicRemediationSpec(
            spec_id="clean_temp_storage",
            goal="Clean temporary cache files to recover disk space",
            capability="ExecuteSystemCommand",
            command="cleanmgr /sagerun:1",
            safe_args=["cleanmgr", "/sagerun:1"],
            preconditions={"disk_space_low": True},
            expected_postconditions={"free_space_increased": True},
            success_criteria=["Temporary files purged"],
            timeout=30.0,
            risk="MODERATE",
            verification_method="CHECK_VOLUME_SPACE",
            verification_spec={"type": "CHECK_VOLUME_SPACE"},
            failure_policy="ABORT_ON_FAIL",
            requires_approval=True,
        ),
    ],
    "baseline_verify": [
        AtomicRemediationSpec(
            spec_id="verify_wmi_service",
            goal="Verify Windows Management Instrumentation service health",
            capability="ExecuteSystemCommand",
            command="sc query winmgmt",
            safe_args=["sc", "query", "winmgmt"],
            preconditions={"telemetry_check_required": True},
            expected_postconditions={"service_status": "RUNNING"},
            success_criteria=["winmgmt service is running"],
            timeout=10.0,
            risk="LOW",
            verification_method="SERVICE_STATUS",
            verification_spec={"type": "SERVICE_STATUS", "service": "winmgmt", "expected_status": "RUNNING"},
            failure_policy="ABORT_ON_FAIL",
            requires_approval=False,
        ),
    ],
}


@dataclass
class RemediationPlan:
    plan_id: str
    problem_id: str
    domain: ProblemDomain
    root_causes: List[str]
    contracts: List[ExecutionContract] = field(default_factory=list)
    dag: Optional[DAG] = None
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "problem_id": self.problem_id,
            "domain": self.domain.value if isinstance(self.domain, ProblemDomain) else str(self.domain),
            "root_causes": list(self.root_causes),
            "contract_count": len(self.contracts),
            "node_ids": list(self.dag.nodes.keys()) if self.dag else [],
        }


class RemediationPlanner:
    """
    Synthesizes targeted RemediationPlans strictly from confirmed root causes using
    atomic remediation DAG nodes.
    Guarantees:
    1. Never executes repairs on unverified symptoms.
    2. Never uses shell=True or command chaining (&&).
    3. Never automatically splits arbitrary LLM-generated command strings.
    4. Only creates nodes from predefined, reviewed remediation capabilities.
    5. Each node has Unique ID, Capability, Typed arguments, Dependencies,
       Preconditions, Expected postconditions, Timeout, Verification, and Failure policy.
    6. If Node 1 fails, Node 2 is blocked and does not execute automatically.
    """

    def _select_specs_for_cause(self, cause: str) -> List[AtomicRemediationSpec]:
        cause_lower = (cause or "").lower()
        # Reject any raw string attempting command chaining
        if "&&" in cause_lower or "||" in cause_lower or ";" in cause_lower:
            return []

        if "dns" in cause_lower:
            return _PREDEFINED_REMEDIATION_SPECS["dns"]
        if "adapter disabled" in cause_lower:
            return _PREDEFINED_REMEDIATION_SPECS["adapter_disabled"]
        if "audiosrv" in cause_lower or "audio service" in cause_lower:
            return _PREDEFINED_REMEDIATION_SPECS["audio_service"]
        if "gateway" in cause_lower or "carrier" in cause_lower or "dhcp" in cause_lower or "wifi" in cause_lower:
            return _PREDEFINED_REMEDIATION_SPECS["network_stack"]
        if "volume full" in cause_lower or "disk" in cause_lower:
            return _PREDEFINED_REMEDIATION_SPECS["storage_cleanup"]
        return _PREDEFINED_REMEDIATION_SPECS["baseline_verify"]

    def plan_remediation(self, diag_result: DiagnosticResult) -> Optional[RemediationPlan]:
        if not diag_result.can_proceed_to_repair or not diag_result.identified_root_causes:
            return None

        plan_id = f"rem_{int(time.time()*1000)}"
        contracts: List[ExecutionContract] = []
        dag = DAG()
        prev_node_id: Optional[str] = None
        node_counter = 0

        for cause in diag_result.identified_root_causes:
            specs = self._select_specs_for_cause(cause)
            for spec in specs:
                node_counter += 1
                node_id = f"RepairNode_{node_counter}"
                deps = [prev_node_id] if prev_node_id else []

                typed_params = {
                    "command": spec.command,
                    "safe_args": list(spec.safe_args),
                    "spec_id": spec.spec_id,
                    "preconditions": dict(spec.preconditions),
                    "expected_postconditions": dict(spec.expected_postconditions),
                    "timeout": spec.timeout,
                    "failure_policy": spec.failure_policy,
                    "requires_approval": spec.requires_approval,
                }

                action = SemanticAction(
                    action_type="REMEDIATE",
                    target=spec.command,
                    parameters=typed_params,
                )

                contract = ExecutionContract(
                    goal=spec.goal,
                    capability=spec.capability,
                    preconditions=dict(spec.preconditions),
                    action=action,
                    expected_state_change=dict(spec.expected_postconditions),
                    success_criteria=list(spec.success_criteria),
                    timeout=spec.timeout,
                    risk=spec.risk,
                    verification_method=spec.verification_method,
                )
                contracts.append(contract)

                node = TaskNode(
                    id=node_id,
                    action=action,
                    dependencies=deps,
                    capability=spec.capability,
                    verification=dict(spec.verification_spec),
                    parameters=typed_params,
                    preconditions=dict(spec.preconditions),
                    expected_postconditions=dict(spec.expected_postconditions),
                    timeout=spec.timeout,
                    failure_policy=spec.failure_policy,
                    requires_approval=spec.requires_approval,
                )
                dag.add_node(node)
                prev_node_id = node_id

        if not contracts:
            return None

        return RemediationPlan(
            plan_id=plan_id,
            problem_id=diag_result.problem_id,
            domain=diag_result.domain,
            root_causes=diag_result.identified_root_causes,
            contracts=contracts,
            dag=dag,
        )
