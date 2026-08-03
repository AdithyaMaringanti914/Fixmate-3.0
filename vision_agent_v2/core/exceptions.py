"""
Module 15: Error Handling
Structured exceptions for the Vision Agent.
"""

class AgentError(Exception):
    """Base exception for all Vision Agent errors."""
    pass

class PlanningError(AgentError):
    """Raised when the planner fails to generate a valid DAG."""
    pass

class VisionError(AgentError):
    """Raised when perception/vision fails to process the screen."""
    pass

class VerificationError(AgentError):
    """Raised when action verification fails."""
    pass

class SDKError(AgentError):
    """Raised when an underlying SDK (e.g., PyAutoGUI, Win32) fails."""
    pass

class ConfigurationError(AgentError):
    """Raised when the agent is misconfigured or encounters fatal schema validation errors."""
    pass

class RecoveryError(AgentError):
    """Raised when the recovery engine exhausts all recovery strategies."""
    pass

class ExecutorError(AgentError):
    """Raised when a specialized executor fails to perform an action."""
    pass

class NetworkError(AgentError):
    """Raised when network communication (e.g., to LLM provider) fails."""
    pass
