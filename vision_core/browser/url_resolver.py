import re
from typing import Dict

class URLResolver:
    """
    Module Task 3: URL Resolver
    Resolves human semantic destination labels into exact canonical web URLs.
    Planner and Browser Plugin pass URLs instead of visual labels.
    """
    
    DEFAULT_MAPPINGS: Dict[str, str] = {
        "gmail": "https://mail.google.com",
        "mail": "https://mail.google.com",
        "google mail": "https://mail.google.com",
        "youtube": "https://www.youtube.com",
        "github": "https://github.com",
        "chatgpt": "https://chat.openai.com",
        "openai": "https://chat.openai.com",
        "google": "https://www.google.com",
        "wikipedia": "https://www.wikipedia.org",
    }
    
    def __init__(self, custom_mappings: Dict[str, str] = None):
        self.mappings = dict(self.DEFAULT_MAPPINGS)
        if custom_mappings:
            self.mappings.update({k.lower().strip(): v for k, v in custom_mappings.items()})

    def resolve(self, target: str) -> str:
        if not target or not isinstance(target, str):
            return "https://www.google.com"
            
        clean_target = target.lower().strip()
        
        # 1. Direct URL check
        if clean_target.startswith("http://") or clean_target.startswith("https://"):
            return target.strip()
            
        # 2. Known alias map lookup
        if clean_target in self.mappings:
            return self.mappings[clean_target]
            
        # 3. Domain pattern check (e.g., "example.org" or "sub.domain.com")
        if re.match(r'^[a-zA-Z0-9-]+(\.[a-zA-Z0-9-]+)+.*$', clean_target):
            return f"https://{clean_target}"

        # 4. Safety Guard: NEVER fabricate a web URL for Windows Settings targets.
        #    This is a belt-and-suspenders check — DestinationClassifier should have
        #    already intercepted these before they reach URLResolver.
        try:
            from vision_core.navigation.windows_settings_resolver import get_settings_resolver
            if get_settings_resolver().is_settings_target(clean_target):
                raise ValueError(
                    f"[URLResolver] SAFETY BLOCK: '{target}' is a Windows Settings destination. "
                    f"It must be handled by NavigateWindowsSettings, not URLResolver. "
                    f"No URL will be fabricated."
                )
        except ImportError:
            pass  # resolver not available, proceed normally

        # 5. Fallback URL formatting — only reached for genuinely unknown targets
        return f"https://www.{clean_target}.com"
