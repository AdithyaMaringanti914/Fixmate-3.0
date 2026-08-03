"""
agent_hud.py – Floating always-on-top overlay for the Vision Agent
Shows live agent log on screen even when the browser is minimized.
"""
import threading
import tkinter as tk
from tkinter import font as tkfont


class AgentHUD:
    """A small semi-transparent floating window that shows agent status."""

    def __init__(self, stop_callback=None):
        self._stop_callback = stop_callback
        self._root = None
        self._log_var = None
        self._status_var = None
        self._thread = None
        self._running = False
        self._pending_lines = []
        self._lock = threading.Lock()

    def start(self):
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run_tk, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._root:
            try:
                self._root.quit()
            except Exception:
                pass
        self._root = None

    def push(self, line: str):
        with self._lock:
            self._pending_lines.append(line)
            if len(self._pending_lines) > 12:
                self._pending_lines.pop(0)

    def _run_tk(self):
        self._root = tk.Tk()
        root = self._root

        root.title("Agent HUD")
        root.attributes("-topmost", True)
        root.attributes("-alpha", 0.88)
        root.overrideredirect(True)   # borderless

        # Position: bottom-right corner
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
        w, h = 420, 280
        root.geometry(f"{w}x{h}+{sw - w - 20}+{sh - h - 60}")
        root.configure(bg="#0d1117")

        mono = tkfont.Font(family="JetBrains Mono", size=8) if "JetBrains Mono" in tkfont.families() \
               else tkfont.Font(family="Consolas", size=8)

        # Header bar (draggable)
        header = tk.Frame(root, bg="#1a1f2e", height=28)
        header.pack(fill="x")
        tk.Label(header, text="⚡ FIXMATE VISION AGENT", fg="#00d4ff",
                 bg="#1a1f2e", font=("Consolas", 9, "bold")).pack(side="left", padx=8, pady=4)

        # Stop button
        stop_btn = tk.Button(header, text="■ STOP", fg="#ff4444", bg="#1a1f2e",
                             activebackground="#2a0000", activeforeground="#ff6666",
                             relief="flat", bd=0, font=("Consolas", 8, "bold"),
                             command=self._on_stop, cursor="hand2")
        stop_btn.pack(side="right", padx=8, pady=4)

        # Log area
        self._log_text = tk.Text(root, bg="#0d1117", fg="#c9d1d9",
                                 font=mono, bd=0, highlightthickness=0,
                                 state="disabled", wrap="word", padx=6, pady=4)
        self._log_text.pack(fill="both", expand=True)

        # Tag colours
        self._log_text.tag_config("action", foreground="#58d68d")
        self._log_text.tag_config("think",  foreground="#f39c12")
        self._log_text.tag_config("error",  foreground="#e74c3c")
        self._log_text.tag_config("info",   foreground="#5dade2")
        self._log_text.tag_config("dim",    foreground="#6e7681")

        # Status bar
        self._status_var = tk.StringVar(value="Initialising...")
        status_bar = tk.Label(root, textvariable=self._status_var,
                              bg="#161b22", fg="#8b949e",
                              font=("Consolas", 7), anchor="w", padx=6)
        status_bar.pack(fill="x", side="bottom")

        # Make header draggable
        self._drag_x = self._drag_y = 0
        header.bind("<ButtonPress-1>",   self._drag_start)
        header.bind("<B1-Motion>",       self._drag_motion)

        root.after(300, self._poll)
        root.mainloop()

    def _drag_start(self, e):
        self._drag_x, self._drag_y = e.x, e.y

    def _drag_motion(self, e):
        if self._root:
            x = self._root.winfo_x() + (e.x - self._drag_x)
            y = self._root.winfo_y() + (e.y - self._drag_y)
            self._root.geometry(f"+{x}+{y}")

    def _on_stop(self):
        if self._stop_callback:
            try:
                self._stop_callback()
            except Exception:
                pass
        self.stop()

    def _poll(self):
        if not self._running or not self._root:
            return
        with self._lock:
            lines = list(self._pending_lines)

        t = self._log_text
        t.config(state="normal")
        t.delete("1.0", "end")
        for line in lines:
            tag = "dim"
            if any(k in line for k in ["→", "✅", "Clicked", "Typed", "Opened", "Pressed"]):
                tag = "action"
            elif "Thinking" in line or "⚡" in line:
                tag = "think"
            elif any(k in line for k in ["error", "Error", "❌", "⚠️"]):
                tag = "error"
            elif any(k in line for k in ["✅ Groq", "PyWinAuto", "🚀", "UI tree", "👁️"]):
                tag = "info"
            t.insert("end", line + "\n", tag)
        t.config(state="disabled")

        self._status_var.set(f"Lines: {len(lines)}  |  Agent active")
        self._root.after(500, self._poll)


# Singleton
_hud = None

def get_hud() -> AgentHUD:
    global _hud
    if _hud is None:
        _hud = AgentHUD()
    return _hud
