import concurrent.futures
from typing import Any, Dict, Optional, Tuple

from agent.collectors.performance import collect_performance_evidence
from agent.collectors.network import collect_network_evidence
from agent.collectors.audio import collect_audio_evidence
from agent.collectors.display import collect_display_evidence
from agent.collectors.storage import collect_storage_evidence
from agent.collectors.browser import collect_browser_evidence
from agent.collectors.desktop import capture_desktop_screenshot, get_foreground_window_info


COLLECTOR_MAP = {
    "performance": collect_performance_evidence,
    "network": collect_network_evidence,
    "audio": collect_audio_evidence,
    "display": collect_display_evidence,
    "storage": collect_storage_evidence,
    "browser": collect_browser_evidence,
}


def collect_evidence_for_category(
    category: str,
    include_screenshot: bool = True,
) -> Tuple[Dict[str, Any], Optional[bytes]]:
    """
    Runs relevant collectors in parallel using a ThreadPoolExecutor.
    Returns: (combined_evidence_dict, screenshot_bytes)
    """
    category = (category or "other").lower()

    # Determine which collectors to execute based on the target category
    selected_collectors = set()
    if category in COLLECTOR_MAP:
        selected_collectors.add(category)

    # Always include baseline performance & desktop context
    selected_collectors.add("performance")

    if category in ["network", "browser"]:
        selected_collectors.add("network")
        selected_collectors.add("browser")
    elif category in ["storage"]:
        selected_collectors.add("storage")
    elif category in ["audio"]:
        selected_collectors.add("audio")
    elif category in ["display"]:
        selected_collectors.add("display")
    elif category in ["other", "update", "security", "printer", "bluetooth"]:
        selected_collectors.add("network")
        selected_collectors.add("storage")

    evidence: Dict[str, Any] = {}
    screenshot_bytes: Optional[bytes] = None

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
        future_to_name = {
            executor.submit(COLLECTOR_MAP[c_name]): c_name
            for c_name in selected_collectors
            if c_name in COLLECTOR_MAP
        }
        # Concurrently grab foreground window and screenshot
        fg_future = executor.submit(get_foreground_window_info)
        ss_future = executor.submit(capture_desktop_screenshot) if include_screenshot else None

        for future in concurrent.futures.as_completed(future_to_name):
            name = future_to_name[future]
            try:
                evidence[name] = future.result(timeout=10)
            except Exception as exc:
                evidence[name] = {"collector_error": str(exc)}

        try:
            evidence["foreground_window"] = fg_future.result(timeout=4)
        except Exception as e:
            evidence["foreground_window"] = {"error": str(e)}

        if ss_future:
            try:
                screenshot_bytes = ss_future.result(timeout=4)
            except Exception:
                screenshot_bytes = None

    return evidence, screenshot_bytes

