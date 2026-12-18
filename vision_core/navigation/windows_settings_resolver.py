"""
WindowsSettingsResolver
=======================
Authoritative registry of verified ms-settings: URIs for Windows 11/10.
This is the SINGLE source of truth for all Windows Settings destinations.

No URI should be invented or guessed. If a mapping doesn't exist, the
resolver returns None, and the caller must fall back to native UI navigation.
"""
import re
from typing import Optional, Dict, List


# ---------------------------------------------------------------------------
# CANONICAL SETTINGS ROUTES
# Verified ms-settings: URIs for Windows 10/11.
# Key: canonical snake_case identifier
# Value: ms-settings: URI string
# ---------------------------------------------------------------------------
SETTINGS_ROUTES: Dict[str, str] = {
    # ── System ──────────────────────────────────────────────────────────────
    "display":              "ms-settings:display",
    "night_light":          "ms-settings:nightlight",
    "sound":                "ms-settings:sound",
    "notifications":        "ms-settings:notifications",
    "focus":                "ms-settings:quiethours",
    "power":                "ms-settings:powersleep",
    "battery":              "ms-settings:batterysaver",
    "storage":              "ms-settings:storagesense",
    "nearby_sharing":       "ms-settings:crossdevice",
    "multitasking":         "ms-settings:multitasking",
    "projecting":           "ms-settings:project",
    "remote_desktop":       "ms-settings:remotedesktop",
    "about":                "ms-settings:about",
    "system":               "ms-settings:system",

    # ── Bluetooth & Devices ──────────────────────────────────────────────────
    "bluetooth":            "ms-settings:bluetooth",
    "printers":             "ms-settings:printers",
    "mouse":                "ms-settings:mousetouchpad",
    "touchpad":             "ms-settings:devices-touchpad",
    "typing":               "ms-settings:typing",
    "pen":                  "ms-settings:pen",
    "autoplay":             "ms-settings:autoplay",
    "usb":                  "ms-settings:usb",
    "cameras":              "ms-settings:camera",
    "mobile_devices":       "ms-settings:mobile-devices",

    # ── Network & Internet ───────────────────────────────────────────────────
    "wifi":                 "ms-settings:network-wifi",
    "ethernet":             "ms-settings:network-ethernet",
    "vpn":                  "ms-settings:network-vpn",
    "mobile_hotspot":       "ms-settings:network-mobilehotspot",
    "airplane_mode":        "ms-settings:network-airplanemode",
    "proxy":                "ms-settings:network-proxy",
    "dial_up":              "ms-settings:network-dialup",
    "network_status":       "ms-settings:network-status",
    "network":              "ms-settings:network-status",

    # ── Personalization ──────────────────────────────────────────────────────
    "personalization":      "ms-settings:personalization",
    "background":           "ms-settings:personalization-background",
    "colors":               "ms-settings:colors",
    "lock_screen":          "ms-settings:lockscreen",
    "themes":               "ms-settings:themes",
    "start_menu":           "ms-settings:personalization-start",
    "taskbar":              "ms-settings:taskbar",
    "fonts":                "ms-settings:fonts",

    # ── Apps ─────────────────────────────────────────────────────────────────
    "apps":                 "ms-settings:appsfeatures",
    "default_apps":         "ms-settings:defaultapps",
    "optional_features":    "ms-settings:optionalfeatures",
    "startup_apps":         "ms-settings:startupapps",
    "offline_maps":         "ms-settings:maps",
    "apps_for_websites":    "ms-settings:appsforwebsites",
    "video_playback":       "ms-settings:videoplayback",

    # ── Accounts ─────────────────────────────────────────────────────────────
    "accounts":             "ms-settings:accounts",
    "your_info":            "ms-settings:yourinfo",
    "email_accounts":       "ms-settings:emailandaccounts",
    "sign_in_options":      "ms-settings:signinoptions",
    "family_group":         "ms-settings:family-group",
    "work_access":          "ms-settings:workplace",
    "other_users":          "ms-settings:otherusers",

    # ── Time & Language ──────────────────────────────────────────────────────
    "date_time":            "ms-settings:dateandtime",
    "region":               "ms-settings:regionformatting",
    "language":             "ms-settings:regionlanguage",
    "speech":               "ms-settings:speech",

    # ── Gaming ───────────────────────────────────────────────────────────────
    "xbox_game_bar":        "ms-settings:gaming-gamebar",
    "game_mode":            "ms-settings:gaming-gamemode",
    "xbox":                 "ms-settings:gaming-gamebar",

    # ── Accessibility ─────────────────────────────────────────────────────────
    "accessibility":        "ms-settings:easeofaccess",
    "narrator":             "ms-settings:easeofaccess-narrator",
    "magnifier":            "ms-settings:easeofaccess-magnifier",
    "color_filters":        "ms-settings:easeofaccess-colorfilter",
    "high_contrast":        "ms-settings:easeofaccess-highcontrast",
    "caption_settings":     "ms-settings:easeofaccess-closedcaptioning",
    "keyboard_ease":        "ms-settings:easeofaccess-keyboard",
    "mouse_ease":           "ms-settings:easeofaccess-mouse",

    # ── Privacy & Security ────────────────────────────────────────────────────
    "privacy":              "ms-settings:privacy",
    "privacy_general":      "ms-settings:privacy-general",
    "location":             "ms-settings:privacy-location",
    "camera_privacy":       "ms-settings:privacy-webcam",
    "microphone":           "ms-settings:privacy-microphone",
    "diagnostics":          "ms-settings:privacy-feedback",
    "activity_history":     "ms-settings:privacy-activityhistory",
    "app_permissions":      "ms-settings:privacy",
    "windows_security":     "ms-settings:windowsdefender",
    "virus_protection":     "ms-settings:windowsdefender",

    # ── Windows Update ────────────────────────────────────────────────────────
    "windows_update":       "ms-settings:windowsupdate",
    "update":               "ms-settings:windowsupdate",
    "delivery_optimization":"ms-settings:delivery-optimization",
    "windows_insider":      "ms-settings:windowsinsider",
}


# ---------------------------------------------------------------------------
# ALIAS MAP
# Natural language aliases → canonical key
# Handles: case variations, extra words, abbreviations, common phrasings.
# ---------------------------------------------------------------------------
ALIAS_MAP: Dict[str, str] = {
    # Display
    "display":                      "display",
    "display settings":             "display",
    "screen settings":              "display",
    "screen display":               "display",
    "display options":              "display",
    "display configuration":        "display",
    "change display settings":      "display",
    "monitor settings":             "display",
    "resolution settings":          "display",
    "screen resolution":            "display",
    "brightness settings":          "display",
    "brightness":                   "display",

    # Sound / Audio
    "sound":                        "sound",
    "sound settings":               "sound",
    "audio settings":               "sound",
    "audio":                        "sound",
    "speaker settings":             "sound",
    "volume settings":              "sound",
    "sound output":                 "sound",

    # Network / WiFi
    "wifi":                         "wifi",
    "wi-fi":                        "wifi",
    "wi fi":                        "wifi",
    "wifi settings":                "wifi",
    "wi-fi settings":               "wifi",
    "wireless":                     "wifi",
    "wireless settings":            "wifi",
    "wireless network":             "wifi",
    "network settings":             "network",
    "network & internet":           "network",
    "network and internet":         "network",
    "internet settings":            "network",
    "network status":               "network_status",

    # Bluetooth
    "bluetooth":                    "bluetooth",
    "bluetooth settings":           "bluetooth",
    "bluetooth & devices":          "bluetooth",

    # System
    "system":                       "system",
    "system settings":              "system",

    # Notifications
    "notifications":                "notifications",
    "notification settings":        "notifications",
    "notification & actions":       "notifications",
    "alerts settings":              "notifications",

    # Power
    "power":                        "power",
    "power settings":               "power",
    "power & sleep":                "power",
    "power and sleep":              "power",
    "sleep settings":               "power",
    "battery":                      "battery",
    "battery settings":             "battery",
    "battery saver":                "battery",

    # Storage
    "storage":                      "storage",
    "storage settings":             "storage",
    "disk usage":                   "storage",
    "storage sense":                "storage",

    # Personalization
    "personalization":              "personalization",
    "personalize":                  "personalization",
    "personalization settings":     "personalization",
    "background":                   "background",
    "desktop background":           "background",
    "wallpaper":                    "background",
    "wallpaper settings":           "background",
    "themes":                       "themes",
    "color settings":               "colors",
    "accent color":                 "colors",
    "taskbar":                      "taskbar",
    "taskbar settings":             "taskbar",
    "lock screen":                  "lock_screen",
    "lock screen settings":         "lock_screen",
    "start menu":                   "start_menu",
    "fonts":                        "fonts",
    "font settings":                "fonts",

    # Apps
    "apps":                         "apps",
    "apps settings":                "apps",
    "applications":                 "apps",
    "installed apps":               "apps",
    "installed applications":       "apps",
    "app settings":                 "apps",
    "uninstall programs":           "apps",
    "default apps":                 "default_apps",
    "startup apps":                 "startup_apps",
    "startup programs":             "startup_apps",

    # Accounts
    "accounts":                     "accounts",
    "account settings":             "accounts",
    "user accounts":                "accounts",
    "your info":                    "your_info",
    "sign in options":              "sign_in_options",
    "login options":                "sign_in_options",
    "sign-in options":              "sign_in_options",
    "password settings":            "sign_in_options",
    "email accounts":               "email_accounts",
    "other users":                  "other_users",
    "family":                       "family_group",

    # Date & Time
    "date time":                    "date_time",
    "date and time":                "date_time",
    "date & time":                  "date_time",
    "time settings":                "date_time",
    "clock settings":               "date_time",
    "timezone":                     "date_time",
    "time zone":                    "date_time",

    # Language
    "language":                     "language",
    "language settings":            "language",
    "region settings":              "region",
    "region":                       "region",
    "region and language":          "language",

    # Accessibility
    "accessibility":                "accessibility",
    "ease of access":               "accessibility",
    "narrator":                     "narrator",
    "magnifier":                    "magnifier",
    "high contrast":                "high_contrast",

    # Mouse / Keyboard
    "mouse":                        "mouse",
    "mouse settings":               "mouse",
    "touchpad":                     "touchpad",
    "touchpad settings":            "touchpad",
    "keyboard":                     "typing",
    "keyboard settings":            "typing",
    "typing":                       "typing",
    "typing settings":              "typing",

    # Privacy
    "privacy":                      "privacy",
    "privacy settings":             "privacy",
    "privacy & security":           "privacy",
    "location":                     "location",
    "location settings":            "location",
    "microphone settings":          "microphone",
    "camera settings":              "camera_privacy",
    "security":                     "windows_security",
    "windows security":             "windows_security",
    "virus protection":             "virus_protection",
    "antivirus":                    "virus_protection",

    # Windows Update
    "windows update":               "windows_update",
    "update settings":              "windows_update",
    "updates":                      "windows_update",
    "check for updates":            "windows_update",
    "update & security":            "windows_update",

    # VPN
    "vpn":                          "vpn",
    "vpn settings":                 "vpn",

    # Printer
    "printers":                     "printers",
    "printer settings":             "printers",
    "printers & scanners":          "printers",
}

# ---------------------------------------------------------------------------
# NAVIGATION GRAPH (parent → children mapping)
# Used for fallback native UI navigation.
# ---------------------------------------------------------------------------
SETTINGS_NAV_GRAPH: Dict[str, Dict] = {
    "root": {
        "label": "Windows Settings",
        "children": {
            "system": {
                "label": "System",
                "children": {
                    "display": {"label": "Display"},
                    "sound": {"label": "Sound"},
                    "notifications": {"label": "Notifications & actions"},
                    "focus": {"label": "Focus"},
                    "power": {"label": "Power & sleep"},
                    "battery": {"label": "Battery saver"},
                    "storage": {"label": "Storage"},
                    "multitasking": {"label": "Multitasking"},
                    "about": {"label": "About"},
                }
            },
            "bluetooth": {
                "label": "Bluetooth & devices",
                "children": {
                    "bluetooth": {"label": "Bluetooth"},
                    "printers": {"label": "Printers & scanners"},
                    "mouse": {"label": "Mouse"},
                    "touchpad": {"label": "Touchpad"},
                    "typing": {"label": "Typing"},
                    "cameras": {"label": "Cameras"},
                }
            },
            "network": {
                "label": "Network & internet",
                "children": {
                    "wifi": {"label": "Wi-Fi"},
                    "ethernet": {"label": "Ethernet"},
                    "vpn": {"label": "VPN"},
                    "mobile_hotspot": {"label": "Mobile hotspot"},
                    "airplane_mode": {"label": "Airplane mode"},
                    "proxy": {"label": "Proxy"},
                }
            },
            "personalization": {
                "label": "Personalization",
                "children": {
                    "background": {"label": "Background"},
                    "colors": {"label": "Colors"},
                    "themes": {"label": "Themes"},
                    "lock_screen": {"label": "Lock screen"},
                    "start_menu": {"label": "Start"},
                    "taskbar": {"label": "Taskbar"},
                    "fonts": {"label": "Fonts"},
                }
            },
            "apps": {
                "label": "Apps",
                "children": {
                    "apps": {"label": "Apps & features"},
                    "default_apps": {"label": "Default apps"},
                    "startup_apps": {"label": "Startup"},
                }
            },
            "accounts": {
                "label": "Accounts",
                "children": {
                    "your_info": {"label": "Your info"},
                    "email_accounts": {"label": "Email & accounts"},
                    "sign_in_options": {"label": "Sign-in options"},
                    "other_users": {"label": "Other users"},
                    "family_group": {"label": "Family & other users"},
                }
            },
            "time_language": {
                "label": "Time & language",
                "children": {
                    "date_time": {"label": "Date & time"},
                    "region": {"label": "Region"},
                    "language": {"label": "Language"},
                    "speech": {"label": "Speech"},
                }
            },
            "gaming": {
                "label": "Gaming",
                "children": {
                    "xbox_game_bar": {"label": "Xbox Game Bar"},
                    "game_mode": {"label": "Game Mode"},
                }
            },
            "accessibility": {
                "label": "Accessibility",
                "children": {
                    "narrator": {"label": "Narrator"},
                    "magnifier": {"label": "Magnifier"},
                    "high_contrast": {"label": "Contrast themes"},
                    "keyboard_ease": {"label": "Keyboard"},
                    "mouse_ease": {"label": "Mouse pointer and touch"},
                }
            },
            "privacy": {
                "label": "Privacy & security",
                "children": {
                    "privacy": {"label": "General"},
                    "location": {"label": "Location"},
                    "camera_privacy": {"label": "Camera"},
                    "microphone": {"label": "Microphone"},
                    "windows_security": {"label": "Windows Security"},
                }
            },
            "windows_update": {
                "label": "Windows Update",
                "children": {
                    "windows_update": {"label": "Windows Update"},
                    "delivery_optimization": {"label": "Delivery Optimization"},
                    "windows_insider": {"label": "Windows Insider Program"},
                }
            },
        }
    }
}


def _normalize(text: str) -> str:
    """
    Normalize a raw target string for alias lookup.
    - Lowercase
    - Strip punctuation (hyphens become spaces, ampersands become 'and')
    - Collapse whitespace
    """
    if not text:
        return ""
    t = text.lower().strip()
    t = t.replace("&", "and")
    t = t.replace("-", " ")
    t = re.sub(r"[^a-z0-9 ]", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


class WindowsSettingsResolver:
    """
    Canonical resolver for Windows Settings destinations.

    Usage:
        resolver = WindowsSettingsResolver()
        uri = resolver.resolve("Display settings")       # "ms-settings:display"
        uri = resolver.resolve("wifi")                   # "ms-settings:network-wifi"
        uri = resolver.resolve("completely unknown")     # None
        is_setting = resolver.is_settings_target("Display settings")  # True
    """

    def __init__(self):
        self._alias_map = ALIAS_MAP
        self._routes = SETTINGS_ROUTES

    def resolve(self, target: str) -> Optional[str]:
        """
        Resolve a natural-language target to an ms-settings: URI.
        Returns None if the target is not a recognized Windows Settings destination.
        Never invents URIs.
        """
        if not target:
            return None

        norm = _normalize(target)
        print(f"[WindowsSettingsResolver] Resolving '{target}' (normalized: '{norm}')")

        # 1. Direct alias lookup (most specific)
        if norm in self._alias_map:
            canonical = self._alias_map[norm]
            uri = self._routes.get(canonical)
            if uri:
                print(f"[WindowsSettingsResolver] Alias match: '{norm}' → '{canonical}' → '{uri}'")
                return uri

        # 2. Partial alias match (target contains a known alias as substring)
        for alias, canonical in self._alias_map.items():
            if alias in norm or norm in alias:
                uri = self._routes.get(canonical)
                if uri:
                    print(f"[WindowsSettingsResolver] Partial match: '{norm}' ~ '{alias}' → '{uri}'")
                    return uri

        # 3. Direct canonical key lookup
        norm_under = norm.replace(" ", "_")
        if norm_under in self._routes:
            uri = self._routes[norm_under]
            print(f"[WindowsSettingsResolver] Canonical key match: '{norm_under}' → '{uri}'")
            return uri

        print(f"[WindowsSettingsResolver] No mapping found for '{target}'. Will not generate a URI.")
        return None

    def is_settings_target(self, target: str) -> bool:
        """
        Returns True if the target is recognized as a Windows Settings destination.
        Use this as a fast membership test before calling resolve().
        """
        if not target:
            return False
        norm = _normalize(target)
        if norm in self._alias_map:
            return True
        for alias in self._alias_map:
            if alias in norm or norm in alias:
                return True
        norm_under = norm.replace(" ", "_")
        if norm_under in self._routes:
            return True
        return False

    def get_nav_path(self, canonical_key: str) -> List[str]:
        """
        Returns the UI navigation path from Settings root to the target page.
        E.g., get_nav_path("display") → ["System", "Display"]
        """
        def _search(node: dict, target_key: str, path: list) -> Optional[List[str]]:
            children = node.get("children", {})
            for key, child in children.items():
                new_path = path + [child.get("label", key)]
                if key == target_key:
                    return new_path
                result = _search(child, target_key, new_path)
                if result is not None:
                    return result
            return None

        result = _search(SETTINGS_NAV_GRAPH["root"], canonical_key, [])
        return result or [canonical_key.replace("_", " ").title()]


# Module-level singleton
_resolver_instance: Optional[WindowsSettingsResolver] = None


def get_settings_resolver() -> WindowsSettingsResolver:
    global _resolver_instance
    if _resolver_instance is None:
        _resolver_instance = WindowsSettingsResolver()
    return _resolver_instance
