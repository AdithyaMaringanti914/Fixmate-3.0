from vision_core.models.types import Goal, DAG
from .workflow_library import WorkflowLibrary
from .validation_engine import ValidationEngine

class TaskGraphBuilder:
    def __init__(self):
        self.validation_engine = ValidationEngine()

    def build(self, goal: Goal) -> DAG:
        # Module 6: Workflow Selection
        dag = WorkflowLibrary.get_workflow(goal)
        
        # Module 13: Strict Validation
        if not self.validation_engine.validate(goal, dag):
            raise ValueError(f"Task Graph Validation Failed for Goal: {goal.goal_id}")
            
        return dag
