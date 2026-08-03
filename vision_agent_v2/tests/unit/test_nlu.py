"""
Module 21: Testing (NLU)
Tests for Semantic Parser extraction.
"""
import unittest
from ...nlu.semantic_parser import SemanticParser
from ...core.llm_adapter.llm_adapter import LLMAdapter

class MockLLMAdapter(LLMAdapter):
    def __init__(self):
        pass
        
    def generate_structured(self, prompt, schema, images=None):
        from ...nlu.semantic_parser import ParsedGoal, SemanticAction, SemanticObject, SemanticParameter
        return ParsedGoal(
            goal_id="test_1",
            description="Open Firefox",
            actions=[
                SemanticAction(
                    verb="OPEN",
                    target_object=SemanticObject(object_type="browser", identifier="Firefox"),
                    confidence=0.9
                )
            ]
        )

class TestNLU(unittest.TestCase):
    def test_semantic_parser(self):
        adapter = MockLLMAdapter()
        parser = SemanticParser(adapter)
        goal = parser.parse_request("Open Firefox")
        
        self.assertEqual(len(goal.actions), 1)
        self.assertEqual(goal.actions[0].verb, "OPEN")
        self.assertEqual(goal.actions[0].target_object.identifier, "Firefox")

if __name__ == "__main__":
    unittest.main()
