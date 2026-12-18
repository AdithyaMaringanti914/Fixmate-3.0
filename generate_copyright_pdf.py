"""
FixMate AI - Copyright Documentation PDF Generator
Generates a formal, professional Software Copyright Documentation Deposit PDF
compliant with statutory copyright deposit guidelines (e.g. US Copyright Office Circular 61 / International Software Copyright).
"""

import os
import re
import html
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    PageBreak,
    Preformatted,
)
from reportlab.pdfgen import canvas

# Sensitive token sanitization patterns
SECRET_PATTERNS = [
    re.compile(r"AQ\.[A-Za-z0-9_-]{30,}"),
    re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"(api_key\s*=\s*['\"])[^'\"]+(['\"])", re.IGNORECASE),
    re.compile(r"(password\s*=\s*['\"])[^'\"]+(['\"])", re.IGNORECASE),
    re.compile(r"(secret\s*=\s*['\"])[^'\"]+(['\"])", re.IGNORECASE),
]

def sanitize_code_line(line: str) -> str:
    """Redact any sensitive API keys or credentials."""
    sanitized = line
    for pat in SECRET_PATTERNS:
        if "api_key" in pat.pattern or "password" in pat.pattern or "secret" in pat.pattern:
            sanitized = pat.sub(r"\g<1>[REDACTED_CREDENTIAL]\g<2>", sanitized)
        else:
            sanitized = pat.sub("[REDACTED_API_KEY]", sanitized)
    return sanitized


class NumberedCanvas(canvas.Canvas):
    """
    Two-pass canvas to dynamically compute and stamp total page count (Page X of Y),
    running headers, and running footers on all pages except the cover page.
    """
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            if self._pageNumber > 1:
                self.draw_decorations(num_pages)
            super().showPage()
        super().save()

    def draw_decorations(self, total_pages: int):
        self.saveState()
        self.setStrokeColor(colors.HexColor("#C0C0C0"))
        self.setLineWidth(0.5)

        # Running Header
        self.line(40, 755, 572, 755)
        self.setFont("Times-Roman", 8)
        self.setFillColor(colors.HexColor("#333333"))
        self.drawString(40, 760, "FIXMATE AI — SOURCE CODE (COMPUTER SOFTWARE)")
        self.drawRightString(572, 760, "COPYRIGHT DEPOSIT DOCUMENTATION")

        # Running Footer
        self.line(40, 42, 572, 42)
        self.setFont("Times-Roman", 8)
        self.drawString(40, 32, "Copyright © 2026 Adithya Maringanti. All rights reserved.")
        page_str = f"Page {self._pageNumber} of {total_pages}"
        self.drawRightString(572, 32, page_str)

        self.restoreState()


def wrap_code_line(line: str, max_len: int = 100) -> list[str]:
    """Wrap a long code line with indentation continuation."""
    if len(line) <= max_len:
        return [line]
    
    parts = []
    # Identify leading whitespace
    indent = len(line) - len(line.lstrip())
    indent_str = " " * (indent + 4)
    
    first = line[:max_len]
    parts.append(first)
    rem = line[max_len:]
    while rem:
        chunk = rem[:(max_len - len(indent_str))]
        parts.append(indent_str + chunk)
        rem = rem[(max_len - len(indent_str)):]
    return parts


def build_copyright_pdf(output_pdf_path: str, repo_base_dir: str):
    doc = SimpleDocTemplate(
        output_pdf_path,
        pagesize=letter,
        leftMargin=40,
        rightMargin=40,
        topMargin=45,
        bottomMargin=45
    )

    styles = getSampleStyleSheet()

    # Styles for Cover Page
    title_style = ParagraphStyle(
        "CoverTitle",
        fontName="Times-Bold",
        fontSize=22,
        leading=28,
        alignment=1, # Center
        textColor=colors.black,
        spaceAfter=6,
    )

    subtitle_style = ParagraphStyle(
        "CoverSubtitle",
        fontName="Times-Italic",
        fontSize=12,
        leading=16,
        alignment=1, # Center
        textColor=colors.HexColor("#333333"),
        spaceAfter=20,
    )

    label_style = ParagraphStyle(
        "MetaLabel",
        fontName="Times-Bold",
        fontSize=9,
        leading=12.5,
        textColor=colors.black,
    )

    value_style = ParagraphStyle(
        "MetaValue",
        fontName="Times-Roman",
        fontSize=9,
        leading=12.5,
        textColor=colors.HexColor("#1A1A1A"),
    )

    # Styles for Source Code
    file_banner_style = ParagraphStyle(
        "FileBanner",
        fontName="Courier-Bold",
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#111111"),
        spaceBefore=14,
        spaceAfter=6,
        keepWithNext=True,
    )

    code_style = ParagraphStyle(
        "CodeLine",
        fontName="Courier",
        fontSize=6.8,
        leading=8.2,
        textColor=colors.HexColor("#222222"),
    )

    story = []

    # =========================================================================
    # 1. FIRST PAGE – COPYRIGHT COVER PAGE
    # =========================================================================
    story.append(Spacer(1, 25))
    story.append(Paragraph("FIXMATE AI", title_style))
    story.append(Paragraph("Source Code – Computer Software", subtitle_style))
    story.append(Spacer(1, 10))

    # Metadata content
    metadata_rows = [
        (
            "Applicant / Author",
            "Adithya Maringanti<br/>"
            "KL University<br/>"
            "Email: 2400030243@kluniversity.in"
        ),
        (
            "Work",
            "<b>FixMate AI</b> — Autonomous Windows Diagnostic, Vision Agent & Self-Healing Operating System Assistant.<br/>"
            "Technology Stack: Python 3.11, Flask, PyWinAuto, Playwright, Tailwind CSS, JavaScript, SQLite, Gemini Multimodal LLM."
        ),
        (
            "File",
            "Primary application source code repository files (3,961 total lines):<br/>"
            "• <code>app.py</code> — Main application runtime server & REST routing engine<br/>"
            "• <code>vision_agent.py</code> — Vision Agent autonomous controller & desktop loop<br/>"
            "• <code>agent/loop.py</code> — Autonomous Diagnose-and-Fix agentic state machine<br/>"
            "• <code>agent/models.py</code> — Pydantic domain models, risk tiers & plan step schema<br/>"
            "• <code>agent/llm.py</code> — Multimodal LLM client, prompt dispatch & structured validation<br/>"
            "• <code>agent/safety.py</code> — Safety policy enforcer, risk rating & emergency stop<br/>"
            "• <code>agent/actions/registry.py</code> — Allowlisted action execution dispatcher<br/>"
            "• <code>agent/actions/powershell_scripts.py</code> — Parameterized OS remediation scripts<br/>"
            "• <code>agent/collectors/__init__.py</code> — Concurrent system telemetry orchestrator<br/>"
            "• <code>agent/collectors/performance.py</code> — Hardware & process diagnostic collector<br/>"
            "• <code>vision_core/orchestrator/unified_router.py</code> — Request classifier & intent router"
        ),
        (
            "Date of preparation",
            "November 22, 2026"
        ),
        (
            "Note",
            "FixMate AI is an original computer software application engineered for autonomous system diagnostics, "
            "real-time OS telemetry collection, safe parameterized remediation, and multimodal vision-guided desktop "
            "automation on Microsoft Windows.<br/><br/>"
            "All original algorithms, finite state machines, diagnostic heuristics, cognitive routing policies, "
            "and execution control mechanisms are the sole intellectual creation and proprietary work of the author.<br/><br/>"
            "This software incorporates standard third-party libraries and open-source components under their "
            "respective permissive licenses: Flask (BSD-3-Clause), PyWinAuto (BSD-3-Clause), Playwright (Apache-2.0), "
            "psutil (BSD-3-Clause), WMI (MIT), PyCAW (MIT), PyAutoGUI (BSD-3-Clause), ReportLab (BSD-3-Clause), "
            "Google GenAI SDK (Apache-2.0), and Tailwind CSS (MIT).<br/>"
            "<i>No claim of copyright ownership is made with respect to any third-party open-source components or standard libraries.</i>"
        ),
    ]

    table_data = []
    for label, val in metadata_rows:
        p_label = Paragraph(f"<b>{label}</b>", label_style)
        p_val = Paragraph(val, value_style)
        table_data.append([p_label, p_val])

    # Two-column metadata table with thin grey borders
    col_widths = [130, 402]
    meta_table = Table(table_data, colWidths=col_widths, repeatRows=0)
    meta_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.white),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        # Thin grey horizontal borders
        ('LINEABOVE', (0, 0), (-1, 0), 0.75, colors.HexColor("#A0A0A0")),
        ('LINEBELOW', (0, 0), (-1, -1), 0.5, colors.HexColor("#D0D0D0")),
    ]))

    story.append(meta_table)
    story.append(Spacer(1, 20))

    notice_style = ParagraphStyle(
        "CoverNotice",
        fontName="Times-Italic",
        fontSize=8,
        leading=10,
        alignment=1, # Center
        textColor=colors.HexColor("#666666"),
    )
    story.append(Paragraph("Copyright Deposit Copy — All Rights Reserved — Confidential & Proprietary", notice_style))

    # Page Break to Second Page
    story.append(PageBreak())

    # =========================================================================
    # 2. SECOND PAGE ONWARDS – APPLICATION SOURCE CODE
    # =========================================================================
    source_files = [
        ("app.py", "app.py"),
        ("vision_agent.py", "vision_agent.py"),
        ("agent/loop.py", "agent/loop.py"),
        ("agent/models.py", "agent/models.py"),
        ("agent/llm.py", "agent/llm.py"),
        ("agent/safety.py", "agent/safety.py"),
        ("agent/actions/registry.py", "agent/actions/registry.py"),
        ("agent/actions/powershell_scripts.py", "agent/actions/powershell_scripts.py"),
        ("agent/collectors/__init__.py", "agent/collectors/__init__.py"),
        ("agent/collectors/performance.py", "agent/collectors/performance.py"),
        ("vision_core/orchestrator/unified_router.py", "vision_core/orchestrator/unified_router.py"),
    ]

    for idx, (display_path, rel_path) in enumerate(source_files, 1):
        full_path = os.path.join(repo_base_dir, rel_path.replace("/", os.sep))
        if not os.path.exists(full_path):
            print(f"[Warning] File not found: {full_path}")
            continue

        with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
            raw_lines = f.readlines()

        total_lines = len(raw_lines)
        banner_text = (
            f"=== [{idx}/{len(source_files)}] FILE: {display_path} "
            f"({total_lines:,} lines) | Path: FixMate/{rel_path} ==="
        )
        story.append(Paragraph(banner_text, file_banner_style))
        story.append(Spacer(1, 4))

        # Render code lines with line numbering and wrapping
        formatted_code_blocks = []
        for line_num, line in enumerate(raw_lines, 1):
            sanitized = sanitize_code_line(line.rstrip("\r\n"))
            # Expand tabs to 4 spaces
            sanitized = sanitized.replace("\t", "    ")
            # Wrap if longer than 98 chars
            wrapped_lines = wrap_code_line(sanitized, max_len=98)
            for sub_idx, sub_line in enumerate(wrapped_lines):
                if sub_idx == 0:
                    prefix = f"{line_num:04d} | "
                else:
                    prefix = "     | ↳ "
                escaped = html.escape(prefix + sub_line)
                # preserve spaces with non-breaking spaces or keep formatted
                escaped = escaped.replace(" ", "&nbsp;")
                story.append(Paragraph(escaped, code_style))

        story.append(Spacer(1, 14))

    print(f"Building PDF at: {output_pdf_path}...")
    doc.build(story, canvasmaker=NumberedCanvas)
    print("PDF build complete!")


if __name__ == "__main__":
    base_dir = os.path.dirname(os.path.abspath(__file__))
    out_pdf = os.path.join(base_dir, "FixMate_AI_Copyright_Documentation.pdf")
    build_copyright_pdf(out_pdf, base_dir)
