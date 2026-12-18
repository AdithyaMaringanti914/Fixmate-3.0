import os
import time
from typing import Any, Dict, List, Optional, Tuple


class BrowserManager:
    """Manages Playwright browser automation with synchronous safety."""
    _instance = None

    def __init__(self):
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = BrowserManager()
        return cls._instance

    def _ensure_page(self):
        if self._page is None or self._page.is_closed():
            try:
                from playwright.sync_api import sync_playwright
                if self._playwright is None:
                    self._playwright = sync_playwright().start()

                # Try connecting to existing browser via CDP if running with remote debugging port
                try:
                    self._browser = self._playwright.chromium.connect_over_cdp("http://localhost:9222")
                    self._context = self._browser.contexts[0] if self._browser.contexts else self._browser.new_context()
                    self._page = self._context.pages[0] if self._context.pages else self._context.new_page()
                except Exception:
                    # Launch headed Edge or Chromium
                    try:
                        self._browser = self._playwright.chromium.launch(channel="msedge", headless=False)
                    except Exception:
                        self._browser = self._playwright.chromium.launch(headless=False)
                    self._context = self._browser.new_context()
                    self._page = self._context.new_page()
            except Exception as e:
                raise RuntimeError(f"Could not initialize Playwright browser: {e}")
        return self._page

    def open(self, url: str) -> Tuple[bool, str]:
        try:
            page = self._ensure_page()
            if not url.startswith("http://") and not url.startswith("https://"):
                url = f"https://{url}"
            page.goto(url, timeout=20000)
            return True, f"Navigated to {url} (Title: '{page.title()}')"
        except Exception as e:
            return False, f"browser_open failed: {e}"

    def click(self, selector: str) -> Tuple[bool, str]:
        try:
            page = self._ensure_page()
            # Try role or text or css selector
            try:
                page.get_by_text(selector, exact=False).first.click(timeout=5000)
                return True, f"Clicked text '{selector}' on page"
            except Exception:
                page.locator(selector).first.click(timeout=5000)
                return True, f"Clicked selector '{selector}' on page"
        except Exception as e:
            return False, f"browser_click failed: {e}"

    def type_text(self, selector: str, text: str) -> Tuple[bool, str]:
        try:
            page = self._ensure_page()
            loc = page.locator(selector).first
            loc.fill(text, timeout=5000)
            return True, f"Typed text into '{selector}'"
        except Exception as e:
            return False, f"browser_type failed: {e}"

    def read_page(self) -> Tuple[bool, str]:
        try:
            page = self._ensure_page()
            content = page.inner_text("body")[:2000]
            return True, f"Page Title: {page.title()}\nURL: {page.url}\nContent excerpt:\n{content}"
        except Exception as e:
            return False, f"browser_read_page failed: {e}"

    def screenshot(self) -> Tuple[bool, bytes]:
        try:
            page = self._ensure_page()
            png_bytes = page.screenshot(type="png")
            return True, png_bytes
        except Exception:
            return False, b""

    def clear_cache(self) -> Tuple[bool, str]:
        try:
            if self._context:
                self._context.clear_cookies()
            return True, "Browser cookies and session cache cleared."
        except Exception as e:
            return False, f"Failed to clear cache: {e}"

    def close(self):
        try:
            if self._browser:
                self._browser.close()
            if self._playwright:
                self._playwright.stop()
        except Exception:
            pass
        self._page = None
        self._context = None
        self._browser = None
        self._playwright = None

