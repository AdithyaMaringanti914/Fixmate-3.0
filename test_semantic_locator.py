from vision_core.models.types import SemanticQuery
from vision_core.perception.semantic_locator import SemanticLocator

def run_tests():
    locator = SemanticLocator()
    screen_state = "dummy_pixels"
    
    print("--- Test 1: Full Query (Should resolve by AutomationId) ---")
    q1 = SemanticQuery(
        automation_id="SubmitButton",
        accessible_name="Submit",
        role="Button",
        ocr_text="Submit"
    )
    e1 = locator.resolve(q1, screen_state)
    assert e1.properties["match"] == "automation_id"
    
    print("\n--- Test 2: Fallback to Accessible Name ---")
    q2 = SemanticQuery(
        accessible_name="Submit",
        role="Button",
        ocr_text="Submit"
    )
    e2 = locator.resolve(q2, screen_state)
    assert e2.properties["match"] == "accessible_name"
    
    print("\n--- Test 3: Fallback to Role ---")
    q3 = SemanticQuery(
        role="Button",
        vision_description="A blue button"
    )
    e3 = locator.resolve(q3, screen_state)
    assert e3.properties["match"] == "role"

    print("\n--- Test 4: Bounding Box Override ---")
    q4 = SemanticQuery(
        bounding_box=(100, 100, 20, 20),
        ocr_text="Login"
    )
    e4 = locator.resolve(q4, screen_state)
    assert e4.properties["match"] == "bounding_box"
    
    print("\n--- Test 5: Fallback to Vision Similarity ---")
    q5 = SemanticQuery(
        vision_description="Profile Icon",
        template_image="profile.png"
    )
    e5 = locator.resolve(q5, screen_state)
    assert e5.properties["match"] == "vision"
    
    print("\n--- Test 6: Fallback to OCR ---")
    q6 = SemanticQuery(
        ocr_text="Next",
        template_image="next.png"
    )
    e6 = locator.resolve(q6, screen_state)
    assert e6.properties["match"] == "ocr"
    
    print("\n--- Test 7: Fallback to Template Matching ---")
    q7 = SemanticQuery(
        template_image="logo.png"
    )
    e7 = locator.resolve(q7, screen_state)
    assert e7.properties["match"] == "template"

    print("\n--- Test 8: Empty Query ---")
    q8 = SemanticQuery()
    e8 = locator.resolve(q8, screen_state)
    assert e8 is None

    print("\nALL TESTS PASSED: Priority cascade functions correctly.")

if __name__ == "__main__":
    run_tests()
