from vision_core.models.types import Goal, SemanticAction
from vision_core.planner.task_graph_builder import TaskGraphBuilder

goal = Goal(goal_id="g1", description="test")
goal.actions = [
    SemanticAction("LAUNCH", "Browser"),
    SemanticAction("NAVIGATE", "Gmail"),
    SemanticAction("COMPOSE"),
    SemanticAction("FILL_RECIPIENT"),
    SemanticAction("FILL_BODY"),
    SemanticAction("SEND")
]

builder = TaskGraphBuilder()
dag = builder.build(goal)

for i, node_id in enumerate(dag.nodes):
    node = dag.nodes[node_id]
    print(f"Node {node_id}: {node.action.action_type} (Capability: {node.capability}) - Deps: {node.dependencies}")

ready = dag.get_ready_nodes()
print(f"Ready nodes count: {len(ready)}, first is {ready[0].id if ready else 'none'}")
