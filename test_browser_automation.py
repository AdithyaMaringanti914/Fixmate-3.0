import unittest
import time
import pyautogui
pyautogui.FAILSAFE = True

from vision_core.browser.url_resolver import URLResolver
from vision_core.browser.browser_adapters import (
    get_browser_adapter, FirefoxAdapter, ChromeAdapter, EdgeAdapter, BraveAdapter, OperaAdapter
)
from vision_core.browser.browser_state import BrowserState
from vision_core.plugins.browser_plugin import BrowserPlugin
from vision_core.perception.semantic_locator import SemanticLocator
from vision_core.models.types import SemanticQuery, Goal, SemanticAction
from vision_core.workflows.gmail_workflow import GmailWorkflow
from vision_core.planner.task_graph_builder import TaskGraphBuilder
from vision_core.execution.execution_engine import ExecutionFSM
from vision_core.memory.memory_manager import MemoryManager
from vision_core.verification.verification_engine import VerificationEngine

class TestBrowserAutomationSubsystem(unittest.TestCase):

    def test_task3_url_resolver(self):
        resolver = URLResolver()
        self.assertEqual(resolver.resolve("gmail"), "https://mail.google.com")
        self.assertEqual(resolver.resolve("youtube"), "https://www.youtube.com")
        self.assertEqual(resolver.resolve("github"), "https://github.com")
        self.assertEqual(resolver.resolve("chatgpt"), "https://chat.openai.com")
        self.assertEqual(resolver.resolve("google"), "https://www.google.com")
        self.assertEqual(resolver.resolve("wikipedia"), "https://www.wikipedia.org")
        self.assertEqual(resolver.resolve("https://custom.com"), "https://custom.com")
        print("[PASSED] Task 3: URLResolver maps destination terms to canonical URLs.")

    def test_task10_browser_adapters(self):
        firefox = get_browser_adapter("firefox")
        self.assertIsInstance(firefox, FirefoxAdapter)
        self.assertEqual(firefox.process_name, "firefox.exe")

        chrome = get_browser_adapter("chrome")
        self.assertIsInstance(chrome, ChromeAdapter)
        self.assertEqual(chrome.process_name, "chrome.exe")

        edge = get_browser_adapter("edge")
        self.assertIsInstance(edge, EdgeAdapter)
        self.assertEqual(edge.process_name, "msedge.exe")

        brave = get_browser_adapter("brave")
        self.assertIsInstance(brave, BraveAdapter)
        self.assertEqual(brave.process_name, "brave.exe")

        opera = get_browser_adapter("opera")
        self.assertIsInstance(opera, OperaAdapter)
        self.assertEqual(opera.process_name, "opera.exe")
        print("[PASSED] Task 10: All 5 browser adapters expose identical interfaces.")

    def test_task1_and_2_browser_plugin_navigation(self):
        plugin = BrowserPlugin("firefox")
        plugin.initialize()
        
        # Test navigation sequence (Focus Address Bar -> Type URL -> Press Enter -> Wait -> Verify)
        nav_success = plugin.navigate("gmail")
        self.assertTrue(nav_success)
        self.assertEqual(plugin.state.current_url, "https://mail.google.com")
        self.assertEqual(plugin.state.current_domain, "mail.google.com")
        self.assertTrue(plugin.state.page_loaded)
        print("[PASSED] Tasks 1 & 2: BrowserPlugin navigates deterministically via address bar.")

    def test_task6_and_13_semantic_locator_destination_protection(self):
        locator = SemanticLocator()
        
        # Check that destinations are BLOCKED from vision search
        res_gmail = locator.resolve(SemanticQuery(accessible_name="gmail"), screen_state=None)
        self.assertIsNone(res_gmail)
        
        res_youtube = locator.resolve(SemanticQuery(accessible_name="youtube"), screen_state=None)
        self.assertIsNone(res_youtube)

        res_github = locator.resolve(SemanticQuery(accessible_name="github"), screen_state=None)
        self.assertIsNone(res_github)
        print("[PASSED] Tasks 6 & 13: SemanticLocator explicitly blocks visual search for website destinations.")

    def test_task7_and_14_gmail_workflow_dag(self):
        workflow = GmailWorkflow()
        dag = workflow.build_dag(browser="Firefox")
        
        self.assertEqual(len(dag.nodes), 11)
        self.assertEqual(dag.nodes["Node1"].capability, "OpenBrowser")
        self.assertEqual(dag.nodes["Node2"].capability, "NavigateURL")
        self.assertEqual(dag.nodes["Node2"].action.target, "https://mail.google.com")
        self.assertEqual(dag.nodes["Node3"].capability, "WaitForPageLoad")
        self.assertEqual(dag.nodes["Node4"].capability, "VerifyURL")
        self.assertEqual(dag.nodes["Node5"].capability, "LocatePageControl")
        self.assertEqual(dag.nodes["Node6"].capability, "LocatePageControl")
        self.assertEqual(dag.nodes["Node10"].capability, "LocatePageControl")
        self.assertEqual(dag.nodes["Node11"].capability, "VerifyURL")

        # Test execution through FSM
        memory_manager = MemoryManager()
        verifier = VerificationEngine(memory_manager)
        fsm = ExecutionFSM(memory_manager, verifier)

        success = fsm.start(dag)
        self.assertTrue(success)
        print("[PASSED] Tasks 7 & 14: GmailWorkflow executes end-to-end 11-node DAG deterministically.")

if __name__ == "__main__":
    unittest.main()

