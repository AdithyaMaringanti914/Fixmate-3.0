"""
agent_hud.py – Floating always-on-top interactive Control Deck for the Vision Agent
Provides live timeline visualization, log display, and real-time execution controls.
"""
import threading
import tkinter as tk
from tkinter import font as tkfont
from typing import Optional, Callable


class AgentHUD:
    """A semi-transparent floating interactive control deck overlay."""

    def __init__(self, stop_callback: Optional[Callable] = None):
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
            if len(self._pending_lines) > 20:
                self._pending_lines.pop(0)

    def _run_tk(self):
        self._root = tk.Tk()
        root = self._root

        root.title("FixMate Agent Control Deck")
        root.attributes("-topmost", True)
        root.attributes("-alpha", 0.92)
        root.overrideredirect(True)   # borderless window

        # Position: bottom-right corner
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
        w, h = 480, 320
        root.geometry(f"{w}x{h}+{sw - w - 20}+{sh - h - 60}")
        root.configure(bg="#F8FAFC", highlightbackground="#CBD5E1", highlightthickness=1)

        mono = tkfont.Font(family="JetBrains Mono", size=8) if "JetBrains Mono" in tkfont.families() \
               else tkfont.Font(family="Consolas", size=8)

        # Header bar (draggable)
        header = tk.Frame(root, bg="#FFFFFF", height=32)
        header.pack(fill="x")
        tk.Label(header, text="⚡ FIXMATE CONTROL CENTER", fg="#2563EB",
                 bg="#FFFFFF", font=("Consolas", 9, "bold")).pack(side="left", padx=8, pady=4)

        # Action Buttons Toolbar
        toolbar = tk.Frame(header, bg="#FFFFFF")
        toolbar.pack(side="right", padx=4)

        btn_style = {"bg": "#EFF6FF", "fg": "#2563EB", "activebackground": "#DBEAFE", "relief": "flat", "bd": 0, "font": ("Consolas", 8, "bold"), "cursor": "hand2"}

        pause_btn = tk.Button(toolbar, text="⏸ PAUSE", command=self._on_pause, **btn_style)
        pause_btn.pack(side="left", padx=2, pady=4)

        resume_btn = tk.Button(toolbar, text="▶ RESUME", command=self._on_resume, **btn_style)
        resume_btn.pack(side="left", padx=2, pady=4)

        skip_btn = tk.Button(toolbar, text="⏭ SKIP", command=self._on_skip, **btn_style)
        skip_btn.pack(side="left", padx=2, pady=4)

        stop_btn = tk.Button(toolbar, text="■ STOP", fg="#DC2626", bg="#FEF2F2",
                             activebackground="#FEE2E2", activeforeground="#B91C1C",
                             relief="flat", bd=0, font=("Consolas", 8, "bold"),
                             command=self._on_stop, cursor="hand2")
        stop_btn.pack(side="left", padx=4, pady=4)

        # Log & Timeline Display Area
        self._log_text = tk.Text(root, bg="#F8FAFC", fg="#0F172A",
                                 font=mono, bd=0, highlightthickness=0,
                                 state="disabled", wrap="word", padx=8, pady=6)
        self._log_text.pack(fill="both", expand=True)

        # Log Tag Styles
        self._log_text.tag_config("action", foreground="#059669")
        self._log_text.tag_config("think",  foreground="#D97706")
        self._log_text.tag_config("error",  foreground="#DC2626")
        self._log_text.tag_config("info",   foreground="#2563EB")
        self._log_text.tag_config("dim",    foreground="#475569")

        # Status Bar
        self._status_var = tk.StringVar(value="Agent Control Center Active")
        status_bar = tk.Label(root, textvariable=self._status_var,
                              bg="#F1F5F9", fg="#475569",
                              font=("Consolas", 7), anchor="w", padx=8, pady=2)
        status_bar.pack(fill="x", side="bottom")

        # Draggable Header Binding
        self._drag_x = self._drag_y = 0
        header.bind("<ButtonPress-1>", self._drag_start)
        header.bind("<B1-Motion>", self._drag_motion)

        root.after(300, self._poll)
        root.mainloop()

    def _drag_start(self, e):
        self._drag_x, self._drag_y = e.x, e.y

    def _drag_motion(self, e):
        if self._root:
            x = self._root.winfo_x() + (e.x - self._drag_x)
            y = self._root.winfo_y() + (e.y - self._drag_y)
            self._root.geometry(f"+{x}+{y}")

    def _on_pause(self):
        try:
            from vision_agent import vision_agent
            vision_agent.pause()
            self.push("⏸️ Execution PAUSED via HUD Deck")
        except Exception as e:
            print(f"[HUD Error] Pause failed: {e}")

    def _on_resume(self):
        try:
            from vision_agent import vision_agent
            vision_agent.resume()
            self.push("▶ Execution RESUMED via HUD Deck")
        except Exception as e:
            print(f"[HUD Error] Resume failed: {e}")

    def _on_skip(self):
        try:
            from vision_agent import vision_agent
            vision_agent.skip_step()
            self.push("⏭️ Current step SKIPPED via HUD Deck")
        except Exception as e:
            print(f"[HUD Error] Skip failed: {e}")

    def _on_stop(self):
        try:
            from vision_agent import vision_agent
            vision_agent.stop()
            self.push("■ Execution STOPPED via HUD Deck")
        except Exception as e:
            print(f"[HUD Error] Stop failed: {e}")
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
            elif "Thinking" in line or "⚡" in line or "Re-planning" in line:
                tag = "think"
            elif any(k in line for k in ["error", "Error", "❌", "⚠️", "failed"]):
                tag = "error"
            elif any(k in line for k in ["▶", "⏸️", "⏭️", "■", "🚀", "Control Center"]):
                tag = "info"
            t.insert("end", line + "\n", tag)
        t.config(state="disabled")

        self._status_var.set(f"Events: {len(lines)} | Status: Active | Ctrl Deck Online")
        self._root.after(400, self._poll)


# Singleton
_hud = None

def get_hud() -> AgentHUD:
    global _hud
    if _hud is None:
        _hud = AgentHUD()
    return _hud
