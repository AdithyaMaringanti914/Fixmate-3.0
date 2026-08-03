"""
Module 21: Testing (Integration)
Tests the end-to-end integration of Planner and DAG generation.
"""
import unittest
from ...nlu.semantic_parser import ParsedGoal, SemanticAction, SemanticObject
from ...planner.dag_builder import DAGBuilder
from ...planner.validator import PlanValidator

class TestPlannerIntegration(unittest.TestCase):
    def test_dag_generation_and_validation(self):
        goal = ParsedGoal(
            goal_id="test_2",
            description="Open Firefox and navigate",
            actions=[
                SemanticAction(
                    verb="OPEN",
                    target_object=SemanticObject(object_type="browser", identifier="Firefox"),
                    confidence=1.0
                ),
                SemanticAction(
                    verb="NAVIGATE",
                    target_object=SemanticObject(object_type="browser", identifier="Firefox"),
                    confidence=1.0
                )
            ]
        )
        
        builder = DAGBuilder()
        dag = builder.build_dag(goal)
        
        self.assertEqual(len(dag.nodes), 2)
        
        validator = PlanValidator()
        is_valid = validator.validate(dag)
        self.assertTrue(is_valid)

if __name__ == "__main__":
    unittest.main()
