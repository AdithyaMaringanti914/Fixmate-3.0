"""
Tests for DestinationClassifier — the destination type classification layer.

These tests verify that:
- Windows Settings targets are NEVER classified as WEBSITE
- Web targets are NEVER classified as WINDOWS_SETTINGS_PAGE
- The same word routes differently based on context (cross-domain tests)
- No URL is ever generated for Settings targets
"""
import pytest
from vision_core.navigation.destination_classifier import (
    DestinationClassifier, DestinationType, NavigationRoute
)


@pytest.fixture
def classifier():
    return DestinationClassifier()


@pytest.mark.unit
class TestWindowsSettingsClassification:
    """Settings targets must NEVER route to NavigateURL."""

    def test_display_settings_classified_as_settings_page(self, classifier):
        result = classifier.classify("Display settings", "NAVIGATE")
        assert result.destination_type == DestinationType.WINDOWS_SETTINGS_PAGE

    def test_display_settings_has_ms_settings_uri(self, classifier):
        result = classifier.classify("Display settings", "NAVIGATE")
        assert result.uri is not None
        assert result.uri.startswith("ms-settings:")

    def test_display_settings_uri_is_correct(self, classifier):
        result = classifier.classify("Display settings", "NAVIGATE")
        assert result.uri == "ms-settings:display"

    def test_display_settings_NOT_website(self, classifier):
        result = classifier.classify("Display settings", "NAVIGATE")
        assert result.destination_type != DestinationType.WEBSITE

    def test_display_settings_route_is_windows_uri(self, classifier):
        result = classifier.classify("Display settings", "NAVIGATE")
        assert result.route == NavigationRoute.WINDOWS_URI

    def test_screen_settings_alias(self, classifier):
        result = classifier.classify("screen settings", "NAVIGATE")
        assert result.destination_type == DestinationType.WINDOWS_SETTINGS_PAGE
        assert result.uri == "ms-settings:display"

    def test_wifi_settings(self, classifier):
        result = classifier.classify("WiFi settings", "NAVIGATE")
        assert result.destination_type == DestinationType.WINDOWS_SETTINGS_PAGE
        assert result.uri == "ms-settings:network-wifi"

    def test_bluetooth_settings(self, classifier):
        result = classifier.classify("Bluetooth settings", "NAVIGATE")
        assert result.destination_type == DestinationType.WINDOWS_SETTINGS_PAGE
        assert result.uri == "ms-settings:bluetooth"

    def test_sound_settings(self, classifier):
        result = classifier.classify("Sound settings", "NAVIGATE")
        assert result.destination_type == DestinationType.WINDOWS_SETTINGS_PAGE
        assert result.uri == "ms-settings:sound"

    def test_apps_settings(self, classifier):
        result = classifier.classify("Apps settings", "NAVIGATE")
        assert result.destination_type == DestinationType.WINDOWS_SETTINGS_PAGE

    def test_windows_update(self, classifier):
        result = classifier.classify("Windows Update", "NAVIGATE")
        assert result.destination_type == DestinationType.WINDOWS_SETTINGS_PAGE
        assert result.uri == "ms-settings:windowsupdate"

    def test_storage_settings(self, classifier):
        result = classifier.classify("Storage settings", "NAVIGATE")
        assert result.destination_type == DestinationType.WINDOWS_SETTINGS_PAGE

    def test_personalization_settings(self, classifier):
        result = classifier.classify("Personalization", "NAVIGATE")
        assert result.destination_type == DestinationType.WINDOWS_SETTINGS_PAGE

    def test_accounts_settings(self, classifier):
        result = classifier.classify("Accounts settings", "NAVIGATE")
        assert result.destination_type == DestinationType.WINDOWS_SETTINGS_PAGE

    def test_network_settings(self, classifier):
        result = classifier.classify("Network settings", "NAVIGATE")
        assert result.destination_type == DestinationType.WINDOWS_SETTINGS_PAGE

    def test_privacy_settings(self, classifier):
        result = classifier.classify("Privacy settings", "NAVIGATE")
        assert result.destination_type == DestinationType.WINDOWS_SETTINGS_PAGE


@pytest.mark.unit
class TestWebsiteClassification:
    """Web targets must NEVER route to NavigateWindowsSettings."""

    def test_gmail_is_website(self, classifier):
        result = classifier.classify("gmail", "NAVIGATE")
        assert result.destination_type == DestinationType.WEBSITE

    def test_gmail_has_browser_route(self, classifier):
        result = classifier.classify("gmail", "NAVIGATE")
        assert result.route == NavigationRoute.BROWSER

    def test_gmail_uri_is_correct(self, classifier):
        result = classifier.classify("gmail", "NAVIGATE")
        assert result.uri == "https://mail.google.com"

    def test_youtube_is_website(self, classifier):
        result = classifier.classify("youtube", "NAVIGATE")
        assert result.destination_type == DestinationType.WEBSITE

    def test_explicit_url_is_website(self, classifier):
        result = classifier.classify("https://www.google.com", "NAVIGATE")
        assert result.destination_type == DestinationType.WEBSITE
        assert result.uri == "https://www.google.com"

    def test_domain_pattern_is_website(self, classifier):
        result = classifier.classify("example.com", "NAVIGATE")
        assert result.destination_type == DestinationType.WEBSITE


@pytest.mark.unit
class TestApplicationClassification:
    """Application targets are correctly identified."""

    def test_firefox_is_application(self, classifier):
        result = classifier.classify("Firefox", "OPEN")
        assert result.destination_type == DestinationType.APPLICATION

    def test_notepad_is_application(self, classifier):
        result = classifier.classify("notepad", "OPEN")
        assert result.destination_type == DestinationType.APPLICATION

    def test_chrome_is_application(self, classifier):
        result = classifier.classify("chrome", "OPEN")
        assert result.destination_type == DestinationType.APPLICATION


@pytest.mark.unit
class TestCrossContextClassification:
    """
    CRITICAL: The same word must route differently depending on context.
    Spec requirement 22.
    """

    def test_display_settings_is_windows_page(self, classifier):
        """'Open Display settings' → WINDOWS_SETTINGS_PAGE"""
        result = classifier.classify("Display settings", "NAVIGATE")
        assert result.destination_type == DestinationType.WINDOWS_SETTINGS_PAGE

    def test_explicit_display_settings_url_is_website(self, classifier):
        """'Open display settings.com' → WEBSITE"""
        result = classifier.classify("https://www.displaysettings.com", "NAVIGATE")
        assert result.destination_type == DestinationType.WEBSITE

    def test_gmail_navigate_is_website(self, classifier):
        """'Navigate to Gmail' → WEBSITE"""
        result = classifier.classify("gmail", "NAVIGATE")
        assert result.destination_type == DestinationType.WEBSITE

    def test_gmail_open_is_website(self, classifier):
        """'Open Gmail' → WEBSITE (not APPLICATION, not WINDOWS_SETTINGS_PAGE)"""
        result = classifier.classify("gmail", "OPEN")
        assert result.destination_type == DestinationType.WEBSITE
        assert result.destination_type != DestinationType.WINDOWS_SETTINGS_PAGE


@pytest.mark.unit
class TestNoFabricatedURL:
    """
    CRITICAL: Settings targets must NEVER produce a fabricated URL.
    """

    def test_display_settings_has_no_http_url(self, classifier):
        result = classifier.classify("Display settings", "NAVIGATE")
        if result.uri:
            assert not result.uri.startswith("http")
        assert result.destination_type != DestinationType.WEBSITE

    def test_wifi_settings_has_no_http_url(self, classifier):
        result = classifier.classify("WiFi settings", "NAVIGATE")
        if result.uri:
            assert not result.uri.startswith("http")

    def test_bluetooth_settings_has_no_fabricated_url(self, classifier):
        result = classifier.classify("Bluetooth settings", "NAVIGATE")
        if result.uri:
            assert "bluetooth settings.com" not in (result.uri or "")
            assert not result.uri.startswith("https://www.")


@pytest.mark.unit
class TestSafetyForUnknownTargets:
    """Truly unknown targets are UNKNOWN, not falsely classified."""

    def test_empty_target_is_unknown(self, classifier):
        result = classifier.classify("", "NAVIGATE")
        assert result.destination_type == DestinationType.UNKNOWN

    def test_completely_unknown_target(self, classifier):
        result = classifier.classify("xyzabcunknowntarget999", "NAVIGATE")
        # Must not be classified as WINDOWS_SETTINGS_PAGE or generate a settings URI
        assert result.destination_type != DestinationType.WINDOWS_SETTINGS_PAGE
        if result.uri:
            assert not result.uri.startswith("ms-settings:")
