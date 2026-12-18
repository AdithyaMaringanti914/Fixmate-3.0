import pytest
from unittest.mock import MagicMock
from vision_core.models.types import SemanticQuery, UIElement
from vision_core.perception.semantic_locator import SemanticLocator

@pytest.mark.unit
def test_semantic_locator_blocks_destinations():
    locator = SemanticLocator()
    
    assert locator.resolve(SemanticQuery(accessible_name="gmail"), screen_state=None) is None
    assert locator.resolve(SemanticQuery(accessible_name="https://youtube.com"), screen_state=None) is None
    assert locator.resolve(SemanticQuery(accessible_name="github.com"), screen_state=None) is None

@pytest.mark.unit
def test_semantic_locator_target_not_found_returns_none():
    """
    CRITICAL FIX 2: Target-not-found must NEVER return success / fake simulated elements.
    """
    locator = SemanticLocator()
    locator.provider = MagicMock()
    locator.provider.vision.return_value = '{"error": "not found"}'
    
    element = locator.resolve(SemanticQuery(accessible_name="NonExistentButton"), screen_state=None)
    assert element is None

@pytest.mark.unit
def test_semantic_locator_provider_error_returns_none():
    locator = SemanticLocator()
    locator.provider = MagicMock()
    locator.provider.vision.side_effect = Exception("API Timeout")
    
    element = locator.resolve(SemanticQuery(accessible_name="SubmitButton"), screen_state=None)
    assert element is None

@pytest.mark.unit
def test_semantic_locator_success_with_coordinates():
    locator = SemanticLocator()
    locator.provider = MagicMock()
    locator.provider.vision.return_value = '{"x": 640, "y": 480}'
    
    element = locator.resolve(SemanticQuery(accessible_name="Compose"), screen_state=None)
    assert element is not None
    assert isinstance(element, UIElement)
    assert element.x == 640
    assert element.y == 480

@pytest.mark.unit
def test_semantic_locator_blocks_synthetic_diagnostic_labels():
    locator = SemanticLocator()
    # Fictional diagnostic labels must be blocked from vision search
    assert locator.resolve(SemanticQuery(accessible_name="WiFi Adapter Status"), screen_state=None) is None
    assert locator.resolve(SemanticQuery(accessible_name="Post-Repair Evidence"), screen_state=None) is None
    assert locator.resolve(SemanticQuery(accessible_name="Diagnostic Result"), screen_state=None) is None

@pytest.mark.unit
def test_semantic_locator_resolves_target_intent():
    from vision_core.models.types import TargetIntent
    locator = SemanticLocator()
    locator.provider = MagicMock()
    locator.provider.vision.return_value = '{"x": 100, "y": 200}'

    intent = TargetIntent(
        semantic_description="Send message button",
        possible_ui_labels=["Send"]
    )
    el = locator.resolve(intent, screen_state=None)
    assert el is not None
    assert el.x == 100
    assert el.y == 200
