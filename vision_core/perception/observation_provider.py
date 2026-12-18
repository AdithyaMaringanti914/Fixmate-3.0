from enum import Enum, auto
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Callable
import logging

logger = logging.getLogger("ObservationProvider")


class ProviderPriority(Enum):
    SYSTEM_API = 1          # Windows/System API (psutil, socket, netsh, registry)
    PROCESS_API = 2         # Process/Application API (service query, process tree)
    BROWSER_DOM = 3         # Browser/DOM automation (CDP, URL state, page title)
    ACCESSIBILITY_UIA = 4   # Accessibility / UI Automation tree
    OCR = 5                 # Optical Character Recognition
    VISION_MODEL = 6        # Multimodal Vision Model (fallback only)
    COORDINATE_FALLBACK = 7 # Raw coordinate interaction (last resort only)


@dataclass
class ObservationRequest:
    query_key: str
    target: str = ""
    domain: str = "SYSTEM"
    acceptable_priorities: List[ProviderPriority] = field(default_factory=list)


@dataclass
class ObservationResult:
    success: bool
    data: Any = None
    provider_used: ProviderPriority = ProviderPriority.SYSTEM_API
    confidence: float = 1.0
    error: str = ""


class ObservationProviderRegistry:
    """
    Deterministic-First Observation Engine.
    Ensures that questions Windows APIs can answer are never sent to a vision model.
    """
    def __init__(self):
        self._handlers: Dict[ProviderPriority, List[Callable[[ObservationRequest], Optional[ObservationResult]]]] = {
            p: [] for p in ProviderPriority
        }
        self._register_default_system_handlers()

    def _register_default_system_handlers(self):
        # 1. System API handler for network/wifi/system telemetry
        def system_api_handler(req: ObservationRequest) -> Optional[ObservationResult]:
            key = req.query_key.lower().strip()
            if "wifi" in key or "adapter" in key or "network" in key:
                try:
                    import psutil
                    stats = psutil.net_if_stats()
                    return ObservationResult(
                        success=True,
                        data={"adapters": {k: v.isup for k, v in stats.items()}},
                        provider_used=ProviderPriority.SYSTEM_API,
                        confidence=1.0
                    )
                except Exception as e:
                    return ObservationResult(success=False, error=str(e), provider_used=ProviderPriority.SYSTEM_API)

            if "cpu" in key:
                try:
                    import psutil
                    return ObservationResult(
                        success=True,
                        data={"cpu_percent": psutil.cpu_percent(interval=0.01)},
                        provider_used=ProviderPriority.SYSTEM_API,
                        confidence=1.0
                    )
                except Exception as e:
                    return ObservationResult(success=False, error=str(e), provider_used=ProviderPriority.SYSTEM_API)

            if "memory" in key or "ram" in key:
                try:
                    import psutil
                    mem = psutil.virtual_memory()
                    return ObservationResult(
                        success=True,
                        data={"total_gb": round(mem.total / (1024**3), 2), "percent": mem.percent},
                        provider_used=ProviderPriority.SYSTEM_API,
                        confidence=1.0
                    )
                except Exception as e:
                    return ObservationResult(success=False, error=str(e), provider_used=ProviderPriority.SYSTEM_API)

            return None

        self._handlers[ProviderPriority.SYSTEM_API].append(system_api_handler)

    def observe(self, request: ObservationRequest) -> ObservationResult:
        """
        Executes observation strictly respecting the priority ladder.
        Never calls Vision if a higher-priority deterministic provider can answer.
        """
        priorities = request.acceptable_priorities or list(ProviderPriority)
        sorted_priorities = sorted(priorities, key=lambda p: p.value)

        for prio in sorted_priorities:
            handlers = self._handlers.get(prio, [])
            for handler in handlers:
                try:
                    res = handler(request)
                    if res and res.success:
                        return res
                except Exception as exc:
                    logger.debug(f"Handler at {prio} raised: {exc}")

        return ObservationResult(
            success=False,
            error=f"No provider satisfied observation for '{request.query_key}'",
            provider_used=ProviderPriority.COORDINATE_FALLBACK,
            confidence=0.0
        )
