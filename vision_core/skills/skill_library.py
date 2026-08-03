from typing import Dict
from .base_skill import BaseSkill

class SkillLibrary:
    def __init__(self):
        self.skills: Dict[str, BaseSkill] = {}
        
    def register(self, skill: BaseSkill):
        self.skills[skill.name] = skill
        
    def execute_skill(self, name: str, params: Dict[str, Any] = None) -> bool:
        skill = self.skills.get(name)
        if skill:
            return skill.execute(params or {})
        return False
