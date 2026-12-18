import pytest
from unittest.mock import MagicMock
from vision_core.nlu.semantic_parser import SemanticParser
from vision_core.models.types import Goal, SemanticAction

@pytest.mark.unit
def test_semantic_parser_success(mock_llm_provider):
    mock_llm_provider.plan.return_value = '''
    {
        "goal_id": "open_and_search",
        "description": "Open Firefox and search",
        "actions": [
            {"action_type": "LAUNCH", "target": "Firefox", "parameters": {}},
            {"action_type": "NAVIGATE", "target": "https://google.com", "parameters": {}}
        ],
        "parameters": {}
    }
    '''
    parser = SemanticParser(mock_llm_provider)
    goal = parser.parse("Open Firefox and navigate to google.com")
    
    assert goal.goal_id == "open_and_search"
    assert goal.description == "Open Firefox and search"
    assert len(goal.actions) == 2
    assert goal.actions[0].action_type == "LAUNCH"
    assert goal.actions[0].target == "Firefox"
    assert goal.actions[1].action_type == "NAVIGATE"
    assert goal.actions[1].target == "https://google.com"

@pytest.mark.unit
def test_semantic_parser_markdown_wrapped_json(mock_llm_provider):
    mock_llm_provider.plan.return_value = '''```json
    {
        "goal_id": "compose_msg",
        "description": "Compose email",
        "actions": [
            {"action_type": "COMPOSE", "target": "Gmail"}
        ]
    }
    ```'''
    parser = SemanticParser(mock_llm_provider)
    goal = parser.parse("Compose an email in Gmail")
    
    assert goal.goal_id == "compose_msg"
    assert len(goal.actions) == 1
    assert goal.actions[0].action_type == "COMPOSE"

@pytest.mark.unit
def test_semantic_parser_handles_invalid_json(mock_llm_provider):
    mock_llm_provider.plan.return_value = "Not valid json at all"
    parser = SemanticParser(mock_llm_provider)
    goal = parser.parse("Do something undefined")
    
    assert goal.goal_id == "error"
    assert "Parsing Error" in goal.description
