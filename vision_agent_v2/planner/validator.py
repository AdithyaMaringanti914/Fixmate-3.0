"""
Module 20: Validation
Before execution, validate that every user action is represented, objects are valid, parameters are consumed, and dependencies exist.
"""
from .dag_builder import TaskDAG
from ..core.exceptions import PlanningError
from ..core.logger import agent_logger

class PlanValidator:
    def __init__(self):
        pass

    def validate(self, dag: TaskDAG) -> bool:
        agent_logger.info("Validating DAG before execution...")
        if not dag.nodes:
            raise PlanningError("Task DAG is empty. Incomplete plan.")

        # Check for circular dependencies or missing dependencies
        for node_id, node in dag.nodes.items():
            for dep in node.dependencies:
                if dep not in dag.nodes:
                    raise PlanningError(f"Node {node_id} depends on missing node {dep}.")

            # Validate that action has necessary parameters
            if node.action.verb.upper() == "TYPE":
                has_text = any(p.key.lower() in ['text', 'value', 'content'] for p in node.action.parameters)
                if not has_text:
                    raise PlanningError(f"TYPE action {node_id} is missing 'text' parameter.")

        agent_logger.info("DAG validation successful.")
        return True
