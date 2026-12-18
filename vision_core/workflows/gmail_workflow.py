from vision_core.models.types import DAG, TaskNode, SemanticAction, ExecutionStatus
from vision_core.browser.url_resolver import URLResolver

class GmailWorkflow:
    """
    Task 7 & 14: Gmail Workflow Builder
    Generates the canonical 11-node deterministic DAG for opening Firefox,
    navigating to Gmail, composing and sending an email.
    """
    def __init__(self):
        self.url_resolver = URLResolver()

    def build_dag(
        self,
        browser: str = "Firefox",
        recipient: str = "user@example.com",
        subject: str = "Test Subject",
        body: str = "Test Email Body"
    ) -> DAG:
        dag = DAG()
        gmail_url = self.url_resolver.resolve("gmail")

        # Node1: Open Firefox
        n1 = TaskNode(
            id="Node1",
            action=SemanticAction(action_type="OPEN", target=browser),
            capability="OpenBrowser",
            verification={"type": "PROCESS_RUNNING", "target": f"{browser.lower()}.exe"}
        )
        dag.add_node(n1)

        # Node2: Navigate https://mail.google.com
        n2 = TaskNode(
            id="Node2",
            action=SemanticAction(action_type="NAVIGATE", target=gmail_url),
            dependencies=["Node1"],
            capability="NavigateURL",
            verification={"type": "URL_MATCH", "target": gmail_url}
        )
        dag.add_node(n2)

        # Node3: Wait Until Gmail Loaded
        n3 = TaskNode(
            id="Node3",
            action=SemanticAction(action_type="WAIT", target="Gmail Loaded"),
            dependencies=["Node2"],
            capability="WaitForPageLoad",
            verification={"type": "PAGE_LOADED"}
        )
        dag.add_node(n3)

        # Node4: Verify Login
        n4 = TaskNode(
            id="Node4",
            action=SemanticAction(action_type="VERIFY", target=gmail_url),
            dependencies=["Node3"],
            capability="VerifyURL",
            verification={"type": "URL_MATCH", "target": gmail_url}
        )
        dag.add_node(n4)

        # Node5: Locate Compose Button
        n5 = TaskNode(
            id="Node5",
            action=SemanticAction(action_type="LOCATE", target="Compose"),
            dependencies=["Node4"],
            capability="LocatePageControl"
        )
        dag.add_node(n5)

        # Node6: Click Compose
        n6 = TaskNode(
            id="Node6",
            action=SemanticAction(action_type="CLICK", target="Compose"),
            dependencies=["Node5"],
            capability="LocatePageControl"
        )
        dag.add_node(n6)

        # Node7: Fill Recipient
        n7 = TaskNode(
            id="Node7",
            action=SemanticAction(action_type="TYPE", target="Recipient", parameters={"text": recipient}),
            dependencies=["Node6"],
            capability="TypeText"
        )
        dag.add_node(n7)

        # Node8: Fill Subject
        n8 = TaskNode(
            id="Node8",
            action=SemanticAction(action_type="TYPE", target="Subject", parameters={"text": subject}),
            dependencies=["Node7"],
            capability="TypeText"
        )
        dag.add_node(n8)

        # Node9: Fill Body
        n9 = TaskNode(
            id="Node9",
            action=SemanticAction(action_type="TYPE", target="Body", parameters={"text": body}),
            dependencies=["Node8"],
            capability="TypeText"
        )
        dag.add_node(n9)

        # Node10: Click Send
        n10 = TaskNode(
            id="Node10",
            action=SemanticAction(action_type="CLICK", target="Send"),
            dependencies=["Node9"],
            capability="LocatePageControl"
        )
        dag.add_node(n10)

        # Node11: Verify Success
        n11 = TaskNode(
            id="Node11",
            action=SemanticAction(action_type="VERIFY", target=gmail_url),
            dependencies=["Node10"],
            capability="VerifyURL",
            verification={"type": "MULTI_SIGNAL"}
        )
        dag.add_node(n11)

        return dag
