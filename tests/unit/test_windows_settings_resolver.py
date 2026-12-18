"""
Tests for WindowsSettingsResolver — the authoritative ms-settings: URI registry.
"""
import pytest
from vision_core.navigation.windows_settings_resolver import (
    WindowsSettingsResolver, get_settings_resolver, _normalize
)


@pytest.fixture
def resolver():
    return WindowsSettingsResolver()


@pytest.mark.unit
class TestWindowsSettingsResolverURI:
    """URI resolution for canonical settings targets."""

    def test_display_settings(self, resolver):
        assert resolver.resolve("Display settings") == "ms-settings:display"

    def test_display_alias_screen_settings(self, resolver):
        assert resolver.resolve("screen settings") == "ms-settings:display"

    def test_display_alias_screen_resolution(self, resolver):
        assert resolver.resolve("screen resolution") == "ms-settings:display"

    def test_wifi_settings(self, resolver):
        assert resolver.resolve("WiFi settings") == "ms-settings:network-wifi"

    def test_wifi_alias_wireless(self, resolver):
        assert resolver.resolve("wireless settings") == "ms-settings:network-wifi"

    def test_wifi_alias_hyphen(self, resolver):
        assert resolver.resolve("Wi-Fi settings") == "ms-settings:network-wifi"

    def test_bluetooth_settings(self, resolver):
        assert resolver.resolve("Bluetooth settings") == "ms-settings:bluetooth"

    def test_sound_settings(self, resolver):
        assert resolver.resolve("Sound settings") == "ms-settings:sound"

    def test_audio_alias(self, resolver):
        assert resolver.resolve("audio settings") == "ms-settings:sound"

    def test_power_settings(self, resolver):
        assert resolver.resolve("Power settings") == "ms-settings:powersleep"

    def test_storage_settings(self, resolver):
        assert resolver.resolve("Storage settings") == "ms-settings:storagesense"

    def test_personalization_settings(self, resolver):
        assert resolver.resolve("Personalization") == "ms-settings:personalization"

    def test_accounts_settings(self, resolver):
        assert resolver.resolve("Accounts") == "ms-settings:accounts"

    def test_windows_update(self, resolver):
        assert resolver.resolve("Windows Update") == "ms-settings:windowsupdate"

    def test_windows_update_alias(self, resolver):
        assert resolver.resolve("update settings") == "ms-settings:windowsupdate"

    def test_privacy_settings(self, resolver):
        assert resolver.resolve("Privacy settings") == "ms-settings:privacy"

    def test_date_time_settings(self, resolver):
        assert resolver.resolve("Date and Time") == "ms-settings:dateandtime"

    def test_mouse_settings(self, resolver):
        assert resolver.resolve("Mouse settings") == "ms-settings:mousetouchpad"

    def test_keyboard_settings(self, resolver):
        assert resolver.resolve("Keyboard settings") == "ms-settings:typing"

    def test_language_settings(self, resolver):
        assert resolver.resolve("Language settings") == "ms-settings:regionlanguage"

    def test_apps_settings(self, resolver):
        assert resolver.resolve("Apps settings") == "ms-settings:appsfeatures"

    def test_installed_applications_alias(self, resolver):
        assert resolver.resolve("installed applications") == "ms-settings:appsfeatures"

    def test_vpn_settings(self, resolver):
        assert resolver.resolve("VPN settings") == "ms-settings:network-vpn"

    def test_network_settings(self, resolver):
        result = resolver.resolve("network settings")
        assert result is not None
        assert result.startswith("ms-settings:")

    def test_lock_screen(self, resolver):
        assert resolver.resolve("lock screen") == "ms-settings:lockscreen"

    def test_taskbar_settings(self, resolver):
        assert resolver.resolve("taskbar settings") == "ms-settings:taskbar"

    def test_wallpaper_alias(self, resolver):
        assert resolver.resolve("wallpaper settings") == "ms-settings:personalization-background"


@pytest.mark.unit
class TestWindowsSettingsResolverMembership:
    """is_settings_target() membership tests."""

    def test_display_is_settings(self, resolver):
        assert resolver.is_settings_target("Display settings") is True

    def test_wifi_is_settings(self, resolver):
        assert resolver.is_settings_target("wifi") is True

    def test_gmail_is_not_settings(self, resolver):
        assert resolver.is_settings_target("gmail") is False

    def test_youtube_is_not_settings(self, resolver):
        assert resolver.is_settings_target("youtube") is False

    def test_firefox_is_not_settings(self, resolver):
        assert resolver.is_settings_target("firefox") is False

    def test_empty_target_is_not_settings(self, resolver):
        assert resolver.is_settings_target("") is False


@pytest.mark.unit
class TestWindowsSettingsResolverUnknown:
    """Unknown targets must return None — never invent URIs."""

    def test_unknown_returns_none(self, resolver):
        assert resolver.resolve("some completely unknown destination xyz") is None

    def test_gmail_returns_none(self, resolver):
        # Gmail is a website — must NOT be resolved to any ms-settings: URI
        assert resolver.resolve("gmail") is None

    def test_firefox_returns_none(self, resolver):
        assert resolver.resolve("Firefox") is None


@pytest.mark.unit
class TestNormalize:
    """Entity normalization tests."""

    def test_lowercase(self):
        assert _normalize("Display Settings") == "display settings"

    def test_ampersand_to_and(self):
        assert _normalize("Privacy & Security") == "privacy and security"

    def test_hyphen_to_space(self):
        assert _normalize("Wi-Fi") == "wi fi"

    def test_collapse_whitespace(self):
        assert _normalize("  display   settings  ") == "display settings"

    def test_remove_punctuation(self):
        assert _normalize("Date & Time!") == "date and time"


@pytest.mark.unit
class TestNavPath:
    """Navigation path resolution for native UI fallback."""

    def test_display_path(self, resolver):
        path = resolver.get_nav_path("display")
        assert "Display" in path or any("display" in p.lower() for p in path)

    def test_wifi_path(self, resolver):
        path = resolver.get_nav_path("wifi")
        assert path is not None
        assert len(path) > 0
