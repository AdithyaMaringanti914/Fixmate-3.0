import pytest
from vision_core.capabilities.registry import CapabilityRegistry
from vision_core.capabilities.library import (
    OpenApplication, CloseApplication, OpenBrowser, NavigateURL,
    TypeText, UnknownCapability
)
from vision_core.models.types import SemanticAction

@pytest.mark.unit
def test_capability_registry_known_capabilities():
    registry = CapabilityRegistry()
    
    assert isinstance(registry.get_capability("OpenApplication"), OpenApplication)
    assert isinstance(registry.get_capability("CloseApplication"), CloseApplication)
    assert isinstance(registry.get_capability("OpenBrowser"), OpenBrowser)
    assert isinstance(registry.get_capability("NavigateURL"), NavigateURL)
    assert isinstance(registry.get_capability("TypeText"), TypeText)
    assert isinstance(registry.get_capability("Type"), TypeText)

@pytest.mark.unit
def test_unknown_capability_returns_unknown_not_open_application():
    """
    CRITICAL FIX 1: Unknown capability must NEVER become OpenApplication.
    """
    registry = CapabilityRegistry()
    
    cap = registry.get_capability("CompletelyUnknownCapability_12345")
    assert not isinstance(cap, OpenApplication)
    assert isinstance(cap, UnknownCapability)
    assert cap.capability_name == "CompletelyUnknownCapability_12345"
    
    # Executing unknown capability must return False
    action = SemanticAction(action_type="UNKNOWN_OP", target="test")
    assert cap.execute(action) is False
    assert cap.verify(action) is False

@pytest.mark.unit
def test_capability_registry_has_and_register():
    registry = CapabilityRegistry()
    
    assert registry.has_capability("OpenBrowser") is True
    assert registry.has_capability("NonExistentCap") is False
    
    custom_cap = TypeText()
    registry.register_capability("CustomType", custom_cap)
    assert registry.has_capability("CustomType") is True
    assert registry.get_capability("CustomType") is custom_cap
