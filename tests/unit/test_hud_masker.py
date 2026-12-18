import pytest
from PIL import Image
from vision_core.models.types import HUDLayout, Rectangle
from vision_core.perception.hud_masker import HUDMasker

@pytest.mark.unit
def test_hud_masker_rectangle():
    desktop = Image.new("RGBA", (1920, 1080), "white")
    layout = HUDLayout(
        goal_panel=Rectangle(1600, 0, 320, 200),
        logs=Rectangle(1600, 200, 320, 300)
    )
    masker = HUDMasker()
    rect_masked = masker.process_screenshot(desktop, layout, strategy="rectangle")
    
    # Inside masked region: (1610, 10) -> black
    assert rect_masked.getpixel((1610, 10)) == (0, 0, 0, 255)
    # Outside masked region: (1500, 10) -> white
    assert rect_masked.getpixel((1500, 10)) == (255, 255, 255, 255)

@pytest.mark.unit
def test_hud_masker_crop():
    desktop = Image.new("RGBA", (1920, 1080), "white")
    layout = HUDLayout(
        goal_panel=Rectangle(1600, 0, 320, 200)
    )
    masker = HUDMasker()
    cropped = masker.process_screenshot(desktop, layout, strategy="crop")
    assert cropped.width == 1600
    assert cropped.height == 1080
