"""
Module 19: Logging
Structured logging for all modules (Input, Output, Duration, Confidence, etc.)
"""
import logging
import sys
import json
from typing import Any, Dict

class AgentLogger:
    def __init__(self, name: str = "VisionAgentV2"):
        self.logger = logging.getLogger(name)
        self.logger.setLevel(logging.DEBUG)
        
        # Console handler
        ch = logging.StreamHandler(sys.stdout)
        ch.setLevel(logging.DEBUG)
        formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
        ch.setFormatter(formatter)
        
        if not self.logger.handlers:
            self.logger.addHandler(ch)

    def log_event(self, module: str, event_type: str, details: Dict[str, Any], level: int = logging.INFO):
        """
        Structured log event.
        Args:
            module: The module emitting the log (e.g., NLU, Planner, OSExecutor)
            event_type: e.g., 'Input', 'Decision', 'Output', 'Verification'
            details: Dictionary containing relevant data like Duration, Confidence.
        """
        message = f"[{module}] [{event_type}] {json.dumps(details, default=str)}"
        self.logger.log(level, message)

    def info(self, message: str):
        self.logger.info(message)

    def error(self, message: str):
        self.logger.error(message)

    def debug(self, message: str):
        self.logger.debug(message)

    def warning(self, message: str):
        self.logger.warning(message)

# Global singleton
agent_logger = AgentLogger()
