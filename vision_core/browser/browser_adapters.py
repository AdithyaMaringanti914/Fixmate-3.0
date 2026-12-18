from abc import ABC, abstractmethod
import time
import pyautogui
from typing import Dict, Type
from vision_core.security.emergency_stop import EmergencyStop, EmergencyStopError

pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.05


def _safe_sleep(duration: float, step: float = 0.05) -> None:
    """Sleep in small increments while checking emergency cancellation."""
    stop = EmergencyStop.get_instance()
    elapsed = 0.0
    while elapsed < duration:
        stop.check()
        sleep_chunk = min(step, duration - elapsed)
        time.sleep(sleep_chunk)
        elapsed += sleep_chunk
    stop.check()


class BrowserAdapterBase(ABC):
    """
    Standard interface exposing unified OS and keystroke automation controls across browser engines.
    """
    @property
    @abstractmethod
    def browser_name(self) -> str:
        pass

    @property
    @abstractmethod
    def process_name(self) -> str:
        pass

    def _before_action(self) -> None:
        stop = EmergencyStop.get_instance()
        stop.check()
        stop.record_action()

    def open(self) -> bool:
        print(f"[{self.browser_name}Adapter] Opening {self.browser_name}...")
        self._before_action()
        pyautogui.press('win')
        _safe_sleep(0.5)
        self._before_action()
        pyautogui.write(self.browser_name, interval=0.03)
        _safe_sleep(0.5)
        self._before_action()
        pyautogui.press('enter')
        _safe_sleep(1.5)
        return True

    def focus_address_bar(self) -> bool:
        print(f"[{self.browser_name}Adapter] Focusing address bar (Ctrl+L)...")
        self._before_action()
        pyautogui.hotkey('ctrl', 'l')
        _safe_sleep(0.3)
        return True

    def clear_address_bar(self) -> bool:
        print(f"[{self.browser_name}Adapter] Clearing address bar...")
        self._before_action()
        pyautogui.hotkey('ctrl', 'a')
        _safe_sleep(0.1)
        self._before_action()
        pyautogui.press('backspace')
        _safe_sleep(0.1)
        return True

    def type_url(self, url: str) -> bool:
        print(f"[{self.browser_name}Adapter] Typing URL: '{url}'")
        self._before_action()
        pyautogui.write(url, interval=0.01)
        _safe_sleep(0.2)
        return True

    def press_enter(self) -> bool:
        print(f"[{self.browser_name}Adapter] Pressing Enter...")
        self._before_action()
        pyautogui.press('enter')
        _safe_sleep(0.5)
        return True

    def refresh(self) -> bool:
        print(f"[{self.browser_name}Adapter] Refreshing page (Ctrl+R)...")
        self._before_action()
        pyautogui.hotkey('ctrl', 'r')
        _safe_sleep(1.0)
        return True

    def back(self) -> bool:
        print(f"[{self.browser_name}Adapter] Navigating Back (Alt+Left)...")
        self._before_action()
        pyautogui.hotkey('alt', 'left')
        _safe_sleep(0.5)
        return True

    def forward(self) -> bool:
        print(f"[{self.browser_name}Adapter] Navigating Forward (Alt+Right)...")
        self._before_action()
        pyautogui.hotkey('alt', 'right')
        _safe_sleep(0.5)
        return True

    def new_tab(self) -> bool:
        print(f"[{self.browser_name}Adapter] Opening New Tab (Ctrl+T)...")
        self._before_action()
        pyautogui.hotkey('ctrl', 't')
        _safe_sleep(0.5)
        return True

    def close_tab(self) -> bool:
        print(f"[{self.browser_name}Adapter] Closing Tab (Ctrl+W)...")
        self._before_action()
        pyautogui.hotkey('ctrl', 'w')
        _safe_sleep(0.5)
        return True

    def switch_tab(self, index: int) -> bool:
        if 1 <= index <= 9:
            print(f"[{self.browser_name}Adapter] Switching to Tab {index} (Ctrl+{index})...")
            self._before_action()
            pyautogui.hotkey('ctrl', str(index))
            _safe_sleep(0.3)
            return True
        return False


class FirefoxAdapter(BrowserAdapterBase):
    @property
    def browser_name(self) -> str: return "firefox"
    @property
    def process_name(self) -> str: return "firefox.exe"


class ChromeAdapter(BrowserAdapterBase):
    @property
    def browser_name(self) -> str: return "chrome"
    @property
    def process_name(self) -> str: return "chrome.exe"


class EdgeAdapter(BrowserAdapterBase):
    @property
    def browser_name(self) -> str: return "edge"
    @property
    def process_name(self) -> str: return "msedge.exe"


class BraveAdapter(BrowserAdapterBase):
    @property
    def browser_name(self) -> str: return "brave"
    @property
    def process_name(self) -> str: return "brave.exe"


class OperaAdapter(BrowserAdapterBase):
    @property
    def browser_name(self) -> str: return "opera"
    @property
    def process_name(self) -> str: return "opera.exe"


_ADAPTER_MAP: Dict[str, Type[BrowserAdapterBase]] = {
    "firefox": FirefoxAdapter,
    "chrome": ChromeAdapter,
    "edge": EdgeAdapter,
    "msedge": EdgeAdapter,
    "brave": BraveAdapter,
    "opera": OperaAdapter,
}

def get_browser_adapter(browser_name: str = "firefox") -> BrowserAdapterBase:
    name_clean = browser_name.lower().strip()
    adapter_cls = _ADAPTER_MAP.get(name_clean, FirefoxAdapter)
    return adapter_cls()
