import pytest
from vision_core.models.types import DAG, TaskNode, SemanticAction
from vision_core.planner.sandbox import ExecutionSandbox

@pytest.mark.unit
def test_sandbox_safe_analysis():
    sandbox = ExecutionSandbox()
    dag = DAG()
    
    action1 = SemanticAction(action_type="NAVIGATE", target="https://example.com")
    node1 = TaskNode(id="n1", action=action1, capability="NavigateURL")
    
    action2 = SemanticAction(action_type="CLICK", target="continue")
    node2 = TaskNode(id="n2", action=action2, capability="LocatePageControl", dependencies=["n1"])
    
    dag.add_node(node1)
    dag.add_node(node2)
    
    analysis = sandbox.analyze(dag)
    
    assert analysis.risk_level == "Safe"
    assert analysis.internet_required is True
    assert analysis.login_required is False
    assert "Network Access" in analysis.required_permissions
    assert "UI Automation" in analysis.required_permissions
    assert analysis.execution_time_sec == 5.0

@pytest.mark.unit
def test_sandbox_high_risk_analysis():
    sandbox = ExecutionSandbox()
    dag = DAG()
    
    action1 = SemanticAction(action_type="DELETE", target="C:\\important\\file.txt")
    node1 = TaskNode(id="n1", action=action1, capability="FileOperation")
    dag.add_node(node1)
    
    analysis = sandbox.analyze(dag)
    
    assert analysis.risk_level == "High"
    assert "File System Access" in analysis.required_permissions

@pytest.mark.unit
def test_sandbox_gmail_analysis():
    sandbox = ExecutionSandbox()
    dag = DAG()
    
    action1 = SemanticAction(action_type="COMPOSE", target="gmail")
    node1 = TaskNode(id="n1", action=action1, capability="OpenBrowser")
    dag.add_node(node1)
    
    analysis = sandbox.analyze(dag)
    
    assert analysis.risk_level == "Moderate"
    assert analysis.internet_required is True
    assert analysis.login_required is True

@pytest.mark.unit
def test_sandbox_disabled_node():
    sandbox = ExecutionSandbox()
    dag = DAG()
    
    action1 = SemanticAction(action_type="DELETE", target="file.txt")
    node1 = TaskNode(id="n1", action=action1, capability="FileOperation")
    node1.enabled = False
    dag.add_node(node1)
    
    analysis = sandbox.analyze(dag)
    
    assert analysis.risk_level == "Safe"
    assert "File System Access" not in analysis.required_permissions
    assert analysis.execution_time_sec == 0.0
