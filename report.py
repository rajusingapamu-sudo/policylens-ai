"""Pure-Python multi-page PDF report generator (no extra dependencies)."""

from __future__ import annotations

from datetime import datetime
import textwrap

from comparison import ComparisonResult

PAGE_WIDTH = 595.28  # A4 points
PAGE_HEIGHT = 841.89
MARGIN_X = 48.0
MARGIN_TOP = 52.0
MARGIN_BOTTOM = 52.0

_UNICODE_REPLACEMENTS = {
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2013": "-",
    "\u2014": "--",
    "\u2022": "-",
    "\u2026": "...",
    "\u00a0": " ",
    "\u20b9": "Rs.",
    "\u20ac": "EUR ",
    "\u00a3": "GBP ",
}


def _clean_text(text: str) -> str:
    """Convert text safely for built-in PDF Helvetica (Latin-1/ASCII)."""
    out = text
    for src, dst in _UNICODE_REPLACEMENTS.items():
        out = out.replace(src, dst)
    out = " ".join(out.split())
    return out.encode("latin-1", errors="replace").decode("latin-1")


def _pdf_escape(text: str) -> str:
    """Escape special PDF literal-string characters."""
    return (
        text.replace("\\", "\\\\")
        .replace("(", "\\(")
        .replace(")", "\\)")
    )


def _wrap(text: str, width_chars: int) -> list[str]:
    cleaned = _clean_text(text)
    if not cleaned:
        return [""]
    return textwrap.wrap(
        cleaned,
        width=width_chars,
        break_long_words=True,
        break_on_hyphens=True,
    ) or [cleaned]


class _PDFPageBuilder:
    """Builds clean A4 PDF pages with automatic pagination and page footers."""

    def __init__(self) -> None:
        self.pages: list[list[str]] = []
        self.commands: list[str] = []
        self.y = PAGE_HEIGHT - MARGIN_TOP
        self._new_page()

    def _new_page(self) -> None:
        if self.commands:
            self.pages.append(self.commands)
        self.commands = []
        self.y = PAGE_HEIGHT - MARGIN_TOP

    def ensure_space(self, needed: float) -> None:
        if self.y - needed < MARGIN_BOTTOM:
            self._new_page()

    def add_rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        fill_rgb: tuple[float, float, float],
        stroke_rgb: tuple[float, float, float] | None = None,
    ) -> None:
        r, g, b = fill_rgb
        if stroke_rgb is None:
            self.commands.append(f"{r:.3f} {g:.3f} {b:.3f} rg {x:.2f} {y:.2f} {w:.2f} {h:.2f} re f")
        else:
            sr, sg, sb = stroke_rgb
            self.commands.append(
                f"{r:.3f} {g:.3f} {b:.3f} rg {sr:.3f} {sg:.3f} {sb:.3f} RG "
                f"0.6 w {x:.2f} {y:.2f} {w:.2f} {h:.2f} re B"
            )

    def add_line(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        rgb: tuple[float, float, float] = (0.85, 0.87, 0.90),
        width: float = 0.7,
    ) -> None:
        r, g, b = rgb
        self.commands.append(
            f"{r:.3f} {g:.3f} {b:.3f} RG {width:.2f} w {x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S"
        )

    def draw_text(
        self,
        x: float,
        y: float,
        text: str,
        *,
        font: str = "F1",
        size: float = 10.0,
        rgb: tuple[float, float, float] = (0.10, 0.12, 0.16),
    ) -> None:
        r, g, b = rgb
        escaped = _pdf_escape(_clean_text(text))
        self.commands.append(
            f"BT /{font} {size:.1f} Tf {r:.3f} {g:.3f} {b:.3f} rg "
            f"1 0 0 1 {x:.2f} {y:.2f} Tm ({escaped}) Tj ET"
        )

    def add_paragraph(
        self,
        text: str,
        *,
        x: float = MARGIN_X,
        font: str = "F1",
        size: float = 9.5,
        leading: float = 13.5,
        width_chars: int = 92,
        rgb: tuple[float, float, float] = (0.15, 0.18, 0.22),
        space_after: float = 4.0,
    ) -> None:
        lines = _wrap(text, width_chars)
        for line in lines:
            self.ensure_space(leading)
            self.draw_text(x, self.y, line, font=font, size=size, rgb=rgb)
            self.y -= leading
        self.y -= space_after

    def add_section_heading(self, title: str, accent_rgb: tuple[float, float, float]) -> None:
        self.ensure_space(36.0)
        self.y -= 8.0
        self.add_rect(MARGIN_X, self.y - 4.0, 4.0, 16.0, accent_rgb)
        self.draw_text(
            MARGIN_X + 10.0,
            self.y,
            title,
            font="F2",
            size=12.5,
            rgb=(0.08, 0.10, 0.14),
        )
        self.y -= 12.0
        self.add_line(MARGIN_X, self.y, PAGE_WIDTH - MARGIN_X, self.y)
        self.y -= 14.0

    def finalize(self) -> bytes:
        if self.commands:
            self.pages.append(self.commands)

        total_pages = len(self.pages)
        for idx, page_cmds in enumerate(self.pages, start=1):
            footer_text = _pdf_escape(
                f"Intelligent Policy Change Detection Report  |  Page {idx} of {total_pages}"
            )
            page_cmds.append(
                f"0.85 0.87 0.90 RG 0.5 w {MARGIN_X:.2f} 36.00 m {PAGE_WIDTH - MARGIN_X:.2f} 36.00 l S"
            )
            page_cmds.append(
                f"BT /F1 8.0 Tf 0.45 0.48 0.53 rg 1 0 0 1 {MARGIN_X:.2f} 24.00 Tm ({footer_text}) Tj ET"
            )

        objects: list[bytes] = []

        def add_obj(body: bytes) -> int:
            objects.append(body)
            return len(objects)

        font_regular_id = add_obj(
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
        )
        font_bold_id = add_obj(
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"
        )
        pages_id = add_obj(b"")  # placeholder
        page_ids: list[int] = []

        for page_cmds in self.pages:
            stream = "\n".join(page_cmds).encode("latin-1", errors="replace")
            content_obj = (
                f"<< /Length {len(stream)} >>\nstream\n".encode("ascii")
                + stream
                + b"\nendstream"
            )
            content_id = add_obj(content_obj)
            page_obj = (
                f"<< /Type /Page /Parent {pages_id} 0 R "
                f"/MediaBox [0 0 {PAGE_WIDTH:.2f} {PAGE_HEIGHT:.2f}] "
                f"/Resources << /Font << /F1 {font_regular_id} 0 R /F2 {font_bold_id} 0 R >> >> "
                f"/Contents {content_id} 0 R >>"
            ).encode("ascii")
            page_ids.append(add_obj(page_obj))

        kids = " ".join(f"{pid} 0 R" for pid in page_ids)
        objects[pages_id - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")
        catalog_id = add_obj(f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii"))

        buf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets: list[int] = [0]
        for obj_num, body in enumerate(objects, start=1):
            offsets.append(len(buf))
            buf.extend(f"{obj_num} 0 obj\n".encode("ascii"))
            buf.extend(body)
            buf.extend(b"\nendobj\n")

        xref_pos = len(buf)
        buf.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
        buf.extend(b"0000000000 65535 f \n")
        for off in offsets[1:]:
            buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))

        buf.extend(
            (
                f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
                f"startxref\n{xref_pos}\n%%EOF\n"
            ).encode("ascii")
        )
        return bytes(buf)


def build_pdf_report(result: ComparisonResult) -> bytes:
    """Create a downloadable multi-page PDF report for a comparison result."""
    pdf = _PDFPageBuilder()
    usable_w = PAGE_WIDTH - 2 * MARGIN_X

    # Header banner
    banner_h = 62.0
    pdf.add_rect(MARGIN_X, pdf.y - banner_h + 12.0, usable_w, banner_h, (0.09, 0.11, 0.15))
    pdf.draw_text(
        MARGIN_X + 16.0,
        pdf.y - 12.0,
        "Policy Change Detection Report",
        font="F2",
        size=18.0,
        rgb=(1.0, 1.0, 1.0),
    )
    pdf.draw_text(
        MARGIN_X + 16.0,
        pdf.y - 32.0,
        f"Generated on {datetime.now().strftime('%d %b %Y, %H:%M')}  |  Engine: {result.engine_used}",
        font="F1",
        size=9.0,
        rgb=(0.80, 0.84, 0.90),
    )
    pdf.y -= banner_h + 10.0

    # Metadata
    pdf.add_paragraph(
        f"Old policy: {result.old_name}",
        font="F2",
        size=9.5,
        leading=13.0,
        width_chars=96,
        space_after=1.0,
    )
    pdf.add_paragraph(
        f"New policy: {result.new_name}",
        font="F2",
        size=9.5,
        leading=13.0,
        width_chars=96,
        space_after=6.0,
    )
    if result.fallback_note:
        pdf.add_paragraph(
            f"Note: {result.fallback_note}",
            size=8.5,
            leading=12.0,
            rgb=(0.45, 0.35, 0.10),
            space_after=6.0,
        )

    # KPI Summary boxes
    counts = result.counts
    cards = [
        ("Similarity", f"{result.similarity_score:.2f}%", (0.15, 0.39, 0.92)),
        ("Added", str(counts["Added"]), (0.09, 0.55, 0.25)),
        ("Removed", str(counts["Removed"]), (0.78, 0.16, 0.16)),
        ("Modified", str(counts["Modified"]), (0.80, 0.43, 0.05)),
        ("Unchanged", str(counts["Unchanged"]), (0.38, 0.42, 0.48)),
    ]
    box_gap = 8.0
    box_w = (usable_w - box_gap * (len(cards) - 1)) / len(cards)
    box_h = 48.0
    pdf.ensure_space(box_h + 16.0)
    box_y = pdf.y - box_h
    for idx, (label, value, accent) in enumerate(cards):
        bx = MARGIN_X + idx * (box_w + box_gap)
        pdf.add_rect(bx, box_y, box_w, box_h, (0.97, 0.98, 0.99), stroke_rgb=(0.85, 0.87, 0.90))
        pdf.add_rect(bx, box_y + box_h - 4.0, box_w, 4.0, accent)
        pdf.draw_text(bx + 10.0, box_y + 28.0, label, font="F1", size=8.5, rgb=(0.35, 0.40, 0.46))
        pdf.draw_text(bx + 10.0, box_y + 11.0, value, font="F2", size=14.0, rgb=(0.08, 0.10, 0.14))
    pdf.y = box_y - 14.0

    # Modified clauses
    pdf.add_section_heading(
        f"Modified Clauses ({counts['Modified']})",
        accent_rgb=(0.80, 0.43, 0.05),
    )
    if not result.modified:
        pdf.add_paragraph("No modified clauses detected.", size=9.5, rgb=(0.40, 0.44, 0.50))
    else:
        for item in result.modified:
            tags = ", ".join(item.tags) if item.tags else "Wording"
            pdf.ensure_space(64.0)
            pdf.add_paragraph(
                f"#{item.index}  |  Similarity: {item.similarity:.1f}%  |  Tags: {tags}",
                font="F2",
                size=9.5,
                leading=13.0,
                rgb=(0.60, 0.30, 0.04),
                space_after=2.0,
            )
            pdf.add_paragraph(
                f"OLD: {item.old_text}",
                x=MARGIN_X + 10.0,
                size=9.0,
                leading=12.5,
                width_chars=92,
                rgb=(0.55, 0.12, 0.12),
                space_after=2.0,
            )
            pdf.add_paragraph(
                f"NEW: {item.new_text}",
                x=MARGIN_X + 10.0,
                size=9.0,
                leading=12.5,
                width_chars=92,
                rgb=(0.07, 0.42, 0.19),
                space_after=8.0,
            )

    # Added clauses
    pdf.add_section_heading(
        f"Added Clauses ({counts['Added']})",
        accent_rgb=(0.09, 0.55, 0.25),
    )
    if not result.added:
        pdf.add_paragraph("No added clauses detected.", size=9.5, rgb=(0.40, 0.44, 0.50))
    else:
        for item in result.added:
            tags = ", ".join(item.tags) if item.tags else "General"
            pdf.ensure_space(34.0)
            pdf.add_paragraph(
                f"+ #{item.index} ({tags}): {item.new_text}",
                size=9.0,
                leading=12.5,
                width_chars=94,
                rgb=(0.07, 0.42, 0.19),
                space_after=6.0,
            )

    # Removed clauses
    pdf.add_section_heading(
        f"Removed Clauses ({counts['Removed']})",
        accent_rgb=(0.78, 0.16, 0.16),
    )
    if not result.removed:
        pdf.add_paragraph("No removed clauses detected.", size=9.5, rgb=(0.40, 0.44, 0.50))
    else:
        for item in result.removed:
            tags = ", ".join(item.tags) if item.tags else "General"
            pdf.ensure_space(34.0)
            pdf.add_paragraph(
                f"- #{item.index} ({tags}): {item.old_text}",
                size=9.0,
                leading=12.5,
                width_chars=94,
                rgb=(0.55, 0.12, 0.12),
                space_after=6.0,
            )

    return pdf.finalize()
