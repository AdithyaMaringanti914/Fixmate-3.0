"""
Integration tests for Windows Settings Navigation.

End-to-end tests verifying that:
"Open Windows Settings and navigate to Display settings"
→ Generates a NavigateWindowsSettings node (NOT NavigateURL)
→ The node carries ms-settings:display URI
→ No fabricated web URL appears anywhere in the DAG
→ Existing Gmail/browser workflows are unaffected
"""
import pytest
from vision_core.models.types import Goal, SemanticAction
from vision_core.planner.task_graph_builder import TaskGraphBuilder


@pytest.mark.integration
class TestDisplaySettingsNavigation:
    """Exact failure scenario from the screenshot — must now pass."""

    @pytest.fixture
    def builder(self):
        return TaskGraphBuilder()

    def test_display_settings_uses_navigate_windows_settings(self, builder):
        """Core test: NAVIGATE to Display settings → NavigateWindowsSettings, not NavigateURL."""
        goal = Goal(goal_id="g_display", description="Open Windows Settings and navigate to the Display settings")
        goal.actions = [
            SemanticAction(action_type="OPEN", target="Windows Settings"),
            SemanticAction(action_type="NAVIGATE", target="Display settings"),
        ]
        dag = builder.build(goal)
        capabilities = [n.capability for n in dag.nodes.values()]
        assert "NavigateWindowsSettings" in capabilities, \
            f"Expected NavigateWindowsSettings in DAG capabilities, got: {capabilities}"

    def test_display_settings_NOT_navigateurl(self, builder):
        """Display settings must NEVER route to NavigateURL."""
        goal = Goal(goal_id="g_display2", description="Navigate to Display settings")
        goal.actions = [SemanticAction(action_type="NAVIGATE", target="Display settings")]
        dag = builder.build(goal)
        capabilities = [n.capability for n in dag.nodes.values()]
        assert "NavigateURL" not in capabilities, \
            f"NavigateURL must NOT appear for a Windows Settings target. Got: {capabilities}"

    def test_display_settings_node_has_ms_settings_uri(self, builder):
        """The NavigateWindowsSettings node must carry ms-settings:display URI."""
        goal = Goal(goal_id="g_uri", description="Navigate to Display settings")
        goal.actions = [SemanticAction(action_type="NAVIGATE", target="Display settings")]
        dag = builder.build(goal)
        settings_nodes = [n for n in dag.nodes.values() if n.capability == "NavigateWindowsSettings"]
        assert settings_nodes, "No NavigateWindowsSettings node found"
        node = settings_nodes[0]
        uri = node.action.parameters.get("uri", "") if node.action.parameters else ""
        assert uri == "ms-settings:display", f"Expected ms-settings:display, got '{uri}'"

    def test_no_fabricated_web_url_in_dag(self, builder):
        """No node in the DAG should carry a web URL for a Settings target."""
        goal = Goal(goal_id="g_nourl", description="Open Windows Settings and navigate to Display settings")
        goal.actions = [
            SemanticAction(action_type="OPEN", target="Windows Settings"),
            SemanticAction(action_type="NAVIGATE", target="Display settings"),
        ]
        dag = builder.build(goal)
        for node in dag.nodes.values():
            target = (node.action.target or "").lower()
            assert "display settings.com" not in target, \
                f"Fabricated URL found in node {node.id}: '{target}'"
            assert target.startswith("http") is False or "display settings" not in target, \
                f"Fabricated HTTP URL for settings in node {node.id}: '{target}'"

    def test_screen_settings_alias_routes_to_navigate_windows_settings(self, builder):
        """Alias 'screen settings' must also route correctly."""
        goal = Goal(goal_id="g_screen", description="Navigate to screen settings")
        goal.actions = [SemanticAction(action_type="NAVIGATE", target="screen settings")]
        dag = builder.build(goal)
        capabilities = [n.capability for n in dag.nodes.values()]
        assert "NavigateWindowsSettings" in capabilities


@pytest.mark.integration
class TestAllSettingsPageRouting:
    """Regression tests: all major Settings pages must route to NavigateWindowsSettings."""

    @pytest.fixture
    def builder(self):
        return TaskGraphBuilder()

    @pytest.mark.parametrize("target", [
        "WiFi settings",
        "Bluetooth settings",
        "Sound settings",
        "Display settings",
        "screen settings",
        "Windows Update",
        "Storage settings",
        "Personalization",
        "Accounts settings",
        "Privacy settings",
        "Apps settings",
        "Power settings",
        "Mouse settings",
        "Keyboard settings",
        "Network settings",
    ])
    def test_settings_page_routes_correctly(self, builder, target):
        goal = Goal(goal_id=f"g_{target.replace(' ', '_')}", description=f"Navigate to {target}")
        goal.actions = [SemanticAction(action_type="NAVIGATE", target=target)]
        dag = builder.build(goal)
        capabilities = [n.capability for n in dag.nodes.values()]
        assert "NavigateWindowsSettings" in capabilities, \
            f"'{target}' should route to NavigateWindowsSettings, got: {capabilities}"
        assert "NavigateURL" not in capabilities, \
            f"'{target}' must NOT route to NavigateURL, got: {capabilities}"


@pytest.mark.integration
class TestExistingWorkflowsUnaffected:
    """Gmail and browser workflows must continue working after this change."""

    @pytest.fixture
    def builder(self):
        return TaskGraphBuilder()

    def test_gmail_workflow_still_works(self, builder):
        goal = Goal(goal_id="gmail_g", description="Open Gmail and compose email")
        goal.actions = [
            SemanticAction(action_type="LAUNCH", target="Firefox"),
            SemanticAction(action_type="COMPOSE", target="gmail")
        ]
        dag = builder.build(goal)
        # Gmail workflow produces 11 nodes (unchanged)
        assert len(dag.nodes) == 11
        assert dag.nodes["Node1"].capability == "OpenBrowser"

    def test_browser_navigation_still_works(self, builder):
        """'Navigate to YouTube' must still produce NavigateURL."""
        goal = Goal(goal_id="g_yt", description="Navigate to YouTube")
        goal.actions = [
            SemanticAction(action_type="LAUNCH", target="Firefox"),
            SemanticAction(action_type="NAVIGATE", target="youtube"),
        ]
        dag = builder.build(goal)
        capabilities = [n.capability for n in dag.nodes.values()]
        assert "NavigateURL" in capabilities, \
            f"YouTube should route to NavigateURL, got: {capabilities}"
        assert "NavigateWindowsSettings" not in capabilities

    def test_youtube_navigate_url_is_correct(self, builder):
        """YouTube navigation must resolve to youtube URL, not ms-settings:."""
        goal = Goal(goal_id="g_yt_url", description="Navigate to YouTube")
        goal.actions = [SemanticAction(action_type="NAVIGATE", target="youtube")]
        dag = builder.build(goal)
        nav_node = next((n for n in dag.nodes.values() if n.capability == "NavigateURL"), None)
        assert nav_node is not None
        assert "youtube" in (nav_node.action.target or "").lower()
        assert not (nav_node.action.target or "").startswith("ms-settings:")

    def test_control_panel_does_not_route_to_navigate_url(self, builder):
        """Control Panel must not trigger a web URL."""
        goal = Goal(goal_id="g_cp", description="Open Control Panel")
        goal.actions = [SemanticAction(action_type="OPEN", target="Control Panel")]
        dag = builder.build(goal)
        for node in dag.nodes.values():
            target = (node.action.target or "").lower()
            assert not target.startswith("https://www.control"), \
                f"Fabricated URL for Control Panel: '{target}'"


@pytest.mark.integration
class TestURLResolverSafetyGuard:
    """The URLResolver must never fabricate URLs for Settings targets."""

    def test_url_resolver_blocks_display_settings(self):
        from vision_core.browser.url_resolver import URLResolver
        resolver = URLResolver()
        import pytest as _pytest
        with _pytest.raises(ValueError, match="SAFETY BLOCK"):
            resolver.resolve("display settings")

    def test_url_resolver_blocks_wifi_settings(self):
        from vision_core.browser.url_resolver import URLResolver
        resolver = URLResolver()
        import pytest as _pytest
        with _pytest.raises(ValueError, match="SAFETY BLOCK"):
            resolver.resolve("wifi settings")

    def test_url_resolver_allows_gmail(self):
        from vision_core.browser.url_resolver import URLResolver
        resolver = URLResolver()
        result = resolver.resolve("gmail")
        assert result == "https://mail.google.com"

    def test_url_resolver_allows_youtube(self):
        from vision_core.browser.url_resolver import URLResolver
        resolver = URLResolver()
        result = resolver.resolve("youtube")
        assert result == "https://www.youtube.com"

    def test_url_resolver_allows_explicit_url(self):
        from vision_core.browser.url_resolver import URLResolver
        resolver = URLResolver()
        result = resolver.resolve("https://example.com")
        assert result == "https://example.com"
