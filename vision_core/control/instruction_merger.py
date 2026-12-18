from typing import List, Dict, Any, Optional
from vision_core.models.types import DAG, TaskNode, ExecutionStatus, SemanticAction
from vision_core.control.workflow_editor import WorkflowEditor

class InstructionMerger:
    """
    Merges new user instructions or modified goals into an active DAG workflow.
    Ensures completed nodes remain untouched and inserts new sub-tasks
    appropriately before terminal or specified steps.
    """
    def __init__(self, semantic_parser: Optional[Any] = None):
        self.semantic_parser = semantic_parser
        self.editor = WorkflowEditor()

    def merge_instruction(self, dag: DAG, current_goal: str, new_instruction: str) -> List[TaskNode]:
        """
        Parses new instruction and inserts generated nodes into remaining DAG workflow.
        Returns the newly created TaskNodes.
        """
        instruction_clean = (new_instruction or "").strip()
        if not instruction_clean:
            return []

        # Find completed and remaining nodes
        completed_node_ids = [nid for nid, n in dag.nodes.items() if n.status in (ExecutionStatus.COMPLETED, ExecutionStatus.SKIPPED)]
        remaining_nodes = [n for n in dag.nodes.values() if n.status in (ExecutionStatus.PENDING, ExecutionStatus.FAILED, ExecutionStatus.BLOCKED)]

        # Determine anchor node to insert after
        anchor_id = completed_node_ids[-1] if completed_node_ids else None

        new_nodes: List[TaskNode] = []
        lowered = instruction_clean.lower()

        # Rule-based heuristics + parser extraction
        if "attach" in lowered:
            new_nodes.append(
                TaskNode(
                    id=f"task_injected_{len(dag.nodes)+1}",
                    capability="ClickElement",
                    action=SemanticAction(action_type="click", target="Attach File Button", parameters={"instruction": instruction_clean}),
                    dependencies=[anchor_id] if anchor_id else [],
                    status=ExecutionStatus.PENDING,
                    reasoning=f"Injected instruction: {instruction_clean}",
                )
            )
        elif "cc" in lowered or "recipient" in lowered:
            new_nodes.append(
                TaskNode(
                    id=f"task_injected_{len(dag.nodes)+1}",
                    capability="TypeText",
                    action=SemanticAction(action_type="type", target="CC Field", parameters={"text": instruction_clean}),
                    dependencies=[anchor_id] if anchor_id else [],
                    status=ExecutionStatus.PENDING,
                    reasoning=f"Injected instruction: {instruction_clean}",
                )
            )
        else:
            new_nodes.append(
                TaskNode(
                    id=f"task_injected_{len(dag.nodes)+1}",
                    capability="CustomInstruction",
                    action=SemanticAction(action_type="custom", target="User Instruction", parameters={"instruction": instruction_clean}),
                    dependencies=[anchor_id] if anchor_id else [],
                    status=ExecutionStatus.PENDING,
                    reasoning=f"Injected instruction: {instruction_clean}",
                )
            )

        for new_node in new_nodes:
            dag.add_node(new_node)
            # Re-link remaining nodes to depend on injected node
            for rem_node in remaining_nodes:
                if anchor_id in rem_node.dependencies or not rem_node.dependencies:
                    if anchor_id in rem_node.dependencies:
                        rem_node.dependencies.remove(anchor_id)
                    rem_node.dependencies.append(new_node.id)

        self.editor.recalculate_dependencies(dag)
        return new_nodes
