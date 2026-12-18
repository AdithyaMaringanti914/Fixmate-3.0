import pytest
from vision_core.models.types import Goal, SemanticAction
from vision_core.planner.task_graph_builder import TaskGraphBuilder

@pytest.mark.unit
def test_task_graph_builder_standard_flow():
    goal = Goal(goal_id="g1", description="Navigate and search")
    goal.actions = [
        SemanticAction(action_type="LAUNCH", target="Firefox"),
        SemanticAction(action_type="NAVIGATE", target="youtube"),
        SemanticAction(action_type="TYPE", target="SearchBox", parameters={"text": "classical music"}),
        SemanticAction(action_type="CLICK", target="Search")
    ]
    
    builder = TaskGraphBuilder()
    dag = builder.build(goal)
    
    assert len(dag.nodes) == 4
    assert dag.nodes["Node1"].capability == "OpenBrowser"
    assert dag.nodes["Node2"].capability == "NavigateURL"
    assert dag.nodes["Node2"].action.target == "https://www.youtube.com" # URL resolved
    assert dag.nodes["Node3"].capability == "TypeText"
    assert dag.nodes["Node4"].capability == "LocatePageControl"
    
    # Check linear dependency chain
    assert dag.nodes["Node1"].dependencies == []
    assert dag.nodes["Node2"].dependencies == ["Node1"]
    assert dag.nodes["Node3"].dependencies == ["Node2"]
    assert dag.nodes["Node4"].dependencies == ["Node3"]

@pytest.mark.unit
def test_unknown_action_never_becomes_open_application():
    """
    CRITICAL FIX 1: Unknown capability must NEVER become OpenApplication.
    """
    goal = Goal(goal_id="unknown_g", description="Execute unknown custom actions")
    goal.actions = [
        SemanticAction(action_type="NONEXISTENT_MAGIC_VERB", target="Something"),
        SemanticAction(action_type="CUSTOM_OP", target="TargetApp")
    ]
    
    builder = TaskGraphBuilder()
    dag = builder.build(goal)
    
    assert dag.nodes["Node1"].capability != "OpenApplication"
    assert dag.nodes["Node1"].capability == "UnknownCapability"
    assert dag.nodes["Node2"].capability != "OpenApplication"
    assert dag.nodes["Node2"].capability == "UnknownCapability"

@pytest.mark.unit
def test_gmail_workflow_delegation():
    goal = Goal(goal_id="gmail_g", description="Open Gmail and compose email")
    goal.actions = [
        SemanticAction(action_type="LAUNCH", target="Firefox"),
        SemanticAction(action_type="COMPOSE", target="gmail")
    ]
    
    builder = TaskGraphBuilder()
    dag = builder.build(goal)
    
    # GmailWorkflow produces 11 nodes
    assert len(dag.nodes) == 11
    assert dag.nodes["Node1"].capability == "OpenBrowser"
    assert dag.nodes["Node2"].capability == "NavigateURL"
    assert dag.nodes["Node7"].capability == "TypeText"
    assert dag.nodes["Node8"].capability == "TypeText"
    assert dag.nodes["Node9"].capability == "TypeText"
    assert dag.nodes["Node10"].capability == "LocatePageControl"
