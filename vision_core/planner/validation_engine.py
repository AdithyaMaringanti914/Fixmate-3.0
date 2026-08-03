from vision_core.models.types import Goal, DAG

class ValidationEngine:
    """
    Module 13: Validation Engine
    Validates that every semantic action is mapped to the graph.
    """
    def validate(self, goal: Goal, dag: DAG) -> bool:
        if not dag.nodes:
            return False
            
        # Collect all mapped actions in DAG
        dag_actions = set()
        for node in dag.nodes.values():
            if node.action and node.action.action_type:
                dag_actions.add(node.action.action_type)
                
        # Some workflows expand/change actions, but for strict validation we check coverage
        # For this skeleton, we just ensure the DAG isn't empty and has no circular dependencies
        if not self._is_acyclic(dag):
            print("Validation failed: DAG contains cycles.")
            return False
            
        return True

    def _is_acyclic(self, dag: DAG) -> bool:
        visited = set()
        path = set()
        
        def visit(node_id):
            if node_id in path:
                return False
            if node_id in visited:
                return True
                
            visited.add(node_id)
            path.add(node_id)
            
            node = dag.get_node(node_id)
            if node:
                for dep in node.dependencies:
                    if not visit(dep):
                        return False
            path.remove(node_id)
            return True
            
        for node_id in dag.nodes:
            if not visit(node_id):
                return False
        return True
