from dataclasses import dataclass, field
from typing import Literal


class ExtractionError(Exception):
    """Raised for unreadable input. ``code`` is shown to the user."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class Row:
    cells: list[str]
    row_number: int  # 1-based position in the source (sheet row / CSV line / JSON record index)
    page_number: int | None = None


@dataclass
class Line:
    text: str
    line_number: int  # 1-based, global across pages
    page_number: int | None = None


@dataclass
class Segment:
    """One candidate logical statement inside a file."""
    index: int
    label: str
    mode: Literal["table", "text"]
    rows: list[Row] = field(default_factory=list)
    lines: list[Line] = field(default_factory=list)
    # Non-tabular context (preamble text, JSON/XML scalar fields) used for metadata extraction.
    context_lines: list[str] = field(default_factory=list)
    header_known: bool = False  # JSON/XML: rows[0] is a synthetic header


@dataclass
class ExtractedDocument:
    file_type: str
    segments: list[Segment]
    page_count: int | None = None
    ocr_used: bool = False
    warnings: list[str] = field(default_factory=list)
