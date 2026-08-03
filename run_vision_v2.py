import os
from vision_core.nlu.semantic_parser import SemanticParser
from vision_core.planner.task_graph_builder import TaskGraphBuilder
from vision_core.execution.scheduler import Scheduler
from vision_core.verification.verifier import Verifier
from vision_core.verification.recovery_engine import RecoveryEngine
from vision_core.memory.memory_manager import MemoryManager

class VisionAgentV2:
    def __init__(self):
        # Initialize Groq client if available, else None
        try:
            from groq import Groq
            self.llm_client = Groq(api_key=os.environ.get("GROQ_API_KEY", "dummy"))
        except ImportError:
            self.llm_client = None
            
        self.memory_manager = MemoryManager()
        self.semantic_parser = SemanticParser(self.llm_client)
        self.task_graph_builder = TaskGraphBuilder()
        self.verifier = Verifier(self.memory_manager)
        self.recovery_engine = RecoveryEngine()
        self.scheduler = Scheduler(self.recovery_engine, self.verifier)
        
    def start(self, user_sentence: str):
        print(f"\n--- Vision Agent V2 Starting ---")
        print(f"Goal: {user_sentence}")
        
        # Phase 1: NLU
        print("\n[Phase 1] Semantic Parsing")
        goal = self.semantic_parser.parse(user_sentence)
        print(f"Goal ID: {goal.goal_id}")
        for a in goal.actions:
            print(f"  -> Extracted Action: {a.action_type} on {a.target} (Params: {a.parameters})")
            
        if goal.goal_id == "error":
            print("Failed to extract goal. Halting.")
            return
            
        # Phase 2: Planning
        print("\n[Phase 2] DAG Generation & Validation")
        try:
            dag = self.task_graph_builder.build(goal)
            print(f"Generated DAG with {len(dag.nodes)} nodes.")
            for n_id, node in dag.nodes.items():
                print(f"  -> Node {n_id}: {node.action.action_type} (Deps: {node.dependencies})")
        except ValueError as e:
            print(f"Validation Error: {e}")
            return
            
        # Phase 3: Execution
        print("\n[Phase 3] Execution Scheduling")
        self.memory_manager.update_world_state()
        success = self.scheduler.execute_dag(dag)
        
        if success:
            print("\n[Result] Workflow completed successfully!")
        else:
            print("\n[Result] Workflow failed.")

if __name__ == "__main__":
    agent = VisionAgentV2()
    
    # Test 1
    agent.start("Open Firefox and compose email")
    
    # Test 2
    agent.start("Open WiFi and connect to KL University")
