from typing import Any, Tuple, Literal
from vision_core.models.types import HUDLayout, Rectangle

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = Any
    ImageDraw = Any

class HUDMasker:
    """
    Module 15: HUD Masker
    Pre-processes screenshots before they reach the Vision Observer to ensure
    the agent's own UI elements do not interfere with perception.
    """
    
    def __init__(self):
        pass
        
    def process_screenshot(self, 
                           image: 'Image.Image', 
                           layout: HUDLayout, 
                           strategy: Literal["rectangle", "alpha", "crop"] = "rectangle") -> 'Image.Image':
        """
        Applies masking to the given PIL Image based on the dynamic HUDLayout.
        """
        # Collect all active regions from layout
        regions = []
        if layout.goal_panel: regions.append(layout.goal_panel)
        if layout.logs: regions.append(layout.logs)
        if layout.buttons: regions.append(layout.buttons)
        if layout.thoughts: regions.append(layout.thoughts)
        if layout.status: regions.append(layout.status)
        if layout.controls: regions.append(layout.controls)
        
        if not regions:
            return image
            
        if strategy == "rectangle":
            return self.apply_rectangle_mask(image, regions, color="black")
        elif strategy == "alpha":
            return self.apply_alpha_mask(image, regions, alpha=0)
        elif strategy == "crop":
            return self.crop_to_desktop(image, layout)
        else:
            raise ValueError(f"Unknown masking strategy: {strategy}")

    def apply_rectangle_mask(self, image: 'Image.Image', regions: list[Rectangle], color: str = "black") -> 'Image.Image':
        """
        Draws solid colored rectangles over the HUD regions.
        """
        img_copy = image.copy()
        draw = ImageDraw.Draw(img_copy)
        for r in regions:
            draw.rectangle([r.x, r.y, r.x + r.width, r.y + r.height], fill=color)
        return img_copy

    def apply_alpha_mask(self, image: 'Image.Image', regions: list[Rectangle], alpha: int = 128) -> 'Image.Image':
        """
        Applies a semi-transparent black overlay to HUD regions.
        Requires image to be in RGBA mode.
        """
        img_rgba = image.convert("RGBA")
        overlay = Image.new("RGBA", img_rgba.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        
        for r in regions:
            # fill with black and specified alpha
            draw.rectangle([r.x, r.y, r.x + r.width, r.y + r.height], fill=(0, 0, 0, alpha))
            
        result = Image.alpha_composite(img_rgba, overlay)
        return result

    def crop_to_desktop(self, image: 'Image.Image', layout: HUDLayout) -> 'Image.Image':
        """
        Heuristic cropping: if the HUD elements are exclusively on the right/left/top/bottom,
        this finds the largest bounding box that DOES NOT contain the HUD elements.
        For simplicity, this assumes a typical sidebar layout where all components 
        are packed together.
        """
        # Find union of all HUD elements
        regions = []
        for prop in ["goal_panel", "logs", "buttons", "thoughts", "status", "controls"]:
            val = getattr(layout, prop)
            if val:
                regions.append(val)
                
        if not regions:
            return image
            
        # Very naive implementation for a Right-Sidebar UI:
        # Assuming HUD is entirely on the right side.
        min_x = min(r.x for r in regions)
        
        # If the UI is taking up the right half:
        if min_x > image.width * 0.5:
            # Crop to the left side
            return image.crop((0, 0, min_x, image.height))
            
        # Fallback to rectangle masking if cropping logic is too complex for the given layout
        return self.apply_rectangle_mask(image, regions, color="black")
