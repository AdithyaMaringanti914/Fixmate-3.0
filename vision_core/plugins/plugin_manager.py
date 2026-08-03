from typing import Dict
from .base_plugin import BasePlugin

class PluginManager:
    def __init__(self):
        self.plugins: Dict[str, BasePlugin] = {}
        
    def register(self, plugin: BasePlugin):
        self.plugins[plugin.name] = plugin
        plugin.initialize()
        
    def get_plugin(self, name: str) -> BasePlugin:
        return self.plugins.get(name)
