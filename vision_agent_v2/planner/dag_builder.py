"""
Module 7: Task Graph (DAG Builder)
Converts Semantic Actions into a Directed Acyclic Graph (DAG) for execution.
"""
from typing import List, Dict, Optional
from pydantic import BaseModel, Field
import uuid

from ..nlu.semantic_parser import ParsedGoal, SemanticAction
from ..core.logger import agent_logger

class ExecutionNode(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    action: SemanticAction
    executor_type: str = Field(description="Which specialized executor handles this node (e.g., OS, BROWSER)")
    dependencies: List[str] = Field(default_factory=list, description="IDs of nodes that must complete before this one")
    status: str = Field(default="PENDING", description="PENDING, IN_PROGRESS, COMPLETED, FAILED")
    retry_count: int = 0
    max_retries: int = 3

class TaskDAG:
    def __init__(self, goal_id: str):
        self.goal_id = goal_id
        self.nodes: Dict[str, ExecutionNode] = {}
        self.adjacency_list: Dict[str, List[str]] = {}
        
    def add_node(self, node: ExecutionNode):
        self.nodes[node.id] = node
        self.adjacency_list[node.id] = []
        for dep in node.dependencies:
            if dep in self.adjacency_list:
                self.adjacency_list[dep].append(node.id)

    def get_ready_nodes(self) -> List[ExecutionNode]:
        ready = []
        for node in self.nodes.values():
            if node.status == "PENDING":
                # Check if all dependencies are COMPLETED
                deps_met = True
                for dep_id in node.dependencies:
                    dep_node = self.nodes.get(dep_id)
                    if not dep_node or dep_node.status != "COMPLETED":
                        deps_met = False
                        break
                if deps_met:
                    ready.append(node)
        return ready

class DAGBuilder:
    def __init__(self):
        pass

    def build_dag(self, goal: ParsedGoal) -> TaskDAG:
        agent_logger.info(f"Building DAG for goal: {goal.goal_id}")
        dag = TaskDAG(goal_id=goal.goal_id)
        
        previous_node_id = None
        for semantic_action in goal.actions:
            # Determine executor type
            executor_type = self._determine_executor(semantic_action)
            
            node = ExecutionNode(
                action=semantic_action,
                executor_type=executor_type
            )
            
            # Simple sequential chaining for now, but allows for parallel branching
            if previous_node_id:
                node.dependencies.append(previous_node_id)
                
            dag.add_node(node)
            previous_node_id = node.id
            
        agent_logger.info(f"DAG built with {len(dag.nodes)} nodes.")
        return dag

    def _determine_executor(self, action: SemanticAction) -> str:
        # Module 9: Specialized Executors mapping
        obj_type = action.target_object.object_type.lower() if action.target_object else ""
        if "browser" in obj_type or "tab" in obj_type or action.verb.upper() in ["NAVIGATE"]:
            return "BROWSER"
        elif "window" in obj_type or action.verb.upper() in ["OPEN", "CLOSE", "SWITCH"]:
            return "OS"
        elif action.verb.upper() in ["TYPE", "PRESS"]:
            return "KEYBOARD"
        elif action.verb.upper() in ["CLICK", "DRAG"]:
            return "MOUSE"
        else:
            return "VISION" # Default fallback
