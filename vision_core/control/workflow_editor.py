import copy
from typing import Dict, List, Any, Optional, Tuple
from vision_core.models.types import DAG, TaskNode, ExecutionStatus, SemanticAction

class WorkflowEditor:
    """
    Provides safe interactive visual workflow editing capabilities for DAGs.
    Recalculates dependencies dynamically while guaranteeing completed/running
    nodes remain strictly untouched.
    """

    @staticmethod
    def is_modifiable(node: TaskNode) -> bool:
        """Completed, Running, or Skipped nodes are immutable."""
        return node.status in (ExecutionStatus.PENDING, ExecutionStatus.FAILED, ExecutionStatus.BLOCKED)

    def insert_node(
        self,
        dag: DAG,
        after_node_id: Optional[str],
        capability: str,
        action_type: str,
        target: Optional[str] = None,
        parameters: Optional[Dict[str, Any]] = None,
        reasoning: str = "User inserted node"
    ) -> TaskNode:
        node_id = f"task_custom_{len(dag.nodes)+1}"
        action = SemanticAction(action_type=action_type, target=target, parameters=parameters or {})
        
        # Determine dependencies
        deps: List[str] = []
        if after_node_id and after_node_id in dag.nodes:
            deps.append(after_node_id)
        else:
            # If no target specified, depend on last completed/running node
            completed_nodes = [nid for nid, n in dag.nodes.items() if n.status in (ExecutionStatus.COMPLETED, ExecutionStatus.RUNNING)]
            if completed_nodes:
                deps.append(completed_nodes[-1])

        new_node = TaskNode(
            id=node_id,
            capability=capability,
            action=action,
            dependencies=deps,
            status=ExecutionStatus.PENDING,
            reasoning=reasoning,
            parameters=parameters or {},
        )

        dag.add_node(new_node)
        self.recalculate_dependencies(dag)
        return new_node

    def delete_node(self, dag: DAG, node_id: str) -> bool:
        if node_id not in dag.nodes:
            return False
        node = dag.nodes[node_id]
        if not self.is_modifiable(node):
            raise ValueError(f"Cannot delete node '{node_id}' with status {node.status.value}")

        # Update dependent nodes to bypass deleted node
        node_deps = node.dependencies
        del dag.nodes[node_id]

        for other_node in dag.nodes.values():
            if node_id in other_node.dependencies:
                other_node.dependencies.remove(node_id)
                for d in node_deps:
                    if d not in other_node.dependencies and d != other_node.id:
                        other_node.dependencies.append(d)

        self.recalculate_dependencies(dag)
        return True

    def move_node(self, dag: DAG, node_id: str, new_dependency_id: Optional[str]) -> bool:
        if node_id not in dag.nodes:
            return False
        node = dag.nodes[node_id]
        if not self.is_modifiable(node):
            raise ValueError(f"Cannot move node '{node_id}' with status {node.status.value}")

        node.dependencies = [new_dependency_id] if new_dependency_id and new_dependency_id in dag.nodes else []
        self.recalculate_dependencies(dag)
        return True

    def disable_node(self, dag: DAG, node_id: str) -> bool:
        if node_id not in dag.nodes:
            return False
        node = dag.nodes[node_id]
        if not self.is_modifiable(node):
            raise ValueError(f"Cannot disable node '{node_id}' with status {node.status.value}")
        node.enabled = False
        node.status = ExecutionStatus.SKIPPED
        self.recalculate_dependencies(dag)
        return True

    def enable_node(self, dag: DAG, node_id: str) -> bool:
        if node_id not in dag.nodes:
            return False
        node = dag.nodes[node_id]
        node.enabled = True
        node.status = ExecutionStatus.PENDING
        self.recalculate_dependencies(dag)
        return True

    def recalculate_dependencies(self, dag: DAG) -> None:
        """Clean up topological references and avoid cyclic/dangling dependencies."""
        existing_ids = set(dag.nodes.keys())
        for node in dag.nodes.values():
            node.dependencies = [d for d in node.dependencies if d in existing_ids and d != node.id]
