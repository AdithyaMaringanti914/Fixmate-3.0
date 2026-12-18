from enum import Enum
from typing import Union

class ProblemDomain(Enum):
    """
    Standard categorization of computer and OS issue domains.
    """
    SYSTEM = "SYSTEM"
    NETWORK = "NETWORK"
    AUDIO = "AUDIO"
    DISPLAY = "DISPLAY"
    STORAGE = "STORAGE"
    PERFORMANCE = "PERFORMANCE"
    APPLICATION = "APPLICATION"
    BROWSER = "BROWSER"
    FILE_SYSTEM = "FILE_SYSTEM"
    SECURITY = "SECURITY"
    ACCOUNT = "ACCOUNT"
    PRINTER = "PRINTER"
    PERIPHERAL = "PERIPHERAL"
    UNKNOWN = "UNKNOWN"

    @classmethod
    def from_string(cls, value: Union[str, "ProblemDomain"]) -> "ProblemDomain":
        if isinstance(value, ProblemDomain):
            return value
        clean = (value or "").strip().upper().replace(" ", "_").replace("-", "_")
        for member in cls:
            if member.value == clean or member.name == clean:
                return member
        return cls.UNKNOWN
