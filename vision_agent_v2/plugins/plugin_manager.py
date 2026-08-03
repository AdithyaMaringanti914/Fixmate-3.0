"""
Module 16: Plugin System
Contains application-specific logic (e.g., Firefox Plugin, Explorer Plugin) to reduce monolithic logic.
"""
from typing import Dict, Optional
from ..planner.dag_builder import ExecutionNode
from ..core.logger import agent_logger

class BasePlugin:
    def get_supported_targets(self) -> list[str]:
        return []

    def before_execute(self, node: ExecutionNode):
        pass

    def after_execute(self, node: ExecutionNode):
        pass

class FirefoxPlugin(BasePlugin):
    def get_supported_targets(self) -> list[str]:
        return ["firefox", "browser"]

    def before_execute(self, node: ExecutionNode):
        if node.action.verb.upper() == "NAVIGATE":
            agent_logger.info("FirefoxPlugin: Ensuring URL is well-formed.")
            for p in node.action.parameters:
                if p.key == "url" and not p.value.startswith("http"):
                    p.value = f"https://{p.value}"

class PluginManager:
    def __init__(self):
        self.plugins: Dict[str, BasePlugin] = {}
        self.register_plugin("firefox", FirefoxPlugin())

    def register_plugin(self, name: str, plugin: BasePlugin):
        self.plugins[name] = plugin

    def get_plugin_for_target(self, target: str) -> Optional[BasePlugin]:
        for plugin in self.plugins.values():
            if target.lower() in plugin.get_supported_targets():
                return plugin
        return None
