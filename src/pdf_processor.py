"""PDF text extraction, scanned-image OCR, heading/article detection, and page-accurate chunking."""

from __future__ import annotations

import csv
import gc
import hashlib
import io
import json
import logging
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import pymupdf
from PIL import Image


@dataclass
class PdfChunk:
    doc_title: str
    filename: str
    page_number: int
    section_heading: str
    chunk_index: int
    content: str


@dataclass
class ProcessedPdf:
    filename: str
    doc_title: str
    file_hash: str
    total_pages: int
    chunks: list[PdfChunk] = field(default_factory=list)
    ocr_pages: list[int] = field(default_factory=list)
    ocr_warning_pages: list[int] = field(default_factory=list)


_EXPLICIT_HEADING_RE = re.compile(
    r"^(?:"
    r"(?:Article|Section|Chapter|Part|Clause|Sub-section|Subsection|Regulation|Rule|Annex|Appendix)\s+"
    r"[A-Za-z0-9IVXLCDM]+(?:[.\-/][A-Za-z0-9]+)*"
    r"(?:\s*[:.\-–—]\s*.{0,100})?"
    r")$",
    re.IGNORECASE,
)

_NUMBERED_HEADING_RE = re.compile(
    r"^(?:\d+(?:\.\d+){1,4})\.?\s+[A-Z][A-Za-z0-9 ,/&()'\"\-–—]{2,100}$"
)

_TOP_NUMBERED_HEADING_RE = re.compile(
    r"^(?:\d+\.)\s+[A-Z][A-Za-z0-9 ,/&()'\"\-–—]{3,90}$"
)

_ALLCAPS_HEADING_RE = re.compile(
    r"^[A-Z][A-Z0-9\s,&/\-–—:()]{4,85}$"
)

_GENERIC_TITLES = {
    "untitled",
    "document",
    "microsoft word",
    "powerpoint presentation",
    "slide 1",
    "pdf",
}


class PdfOcrEngine:
    """Extracts text from scanned PDF pages via local Tesseract OCR or Gemini Vision fallback."""

    def __init__(
        self,
        provider: str = "auto",
        dpi: int = 150,
        language: str = "eng",
        gemini_api_key: str = "",
        gemini_model: str = "gemini-3.8-flash",
        logger: logging.Logger | None = None,
    ) -> None:
        self.provider = (provider or "auto").strip().lower()
        self.dpi = dpi
        self.language = language or "eng"
        self.gemini_api_key = gemini_api_key.strip()
        self.gemini_model = gemini_model or "gemini-3.8-flash"
        self.logger = logger or logging.getLogger("bank_audit_bot")
        self._tesseract_available = shutil.which("tesseract") is not None
        self._gemini_client = None

    def _get_gemini_client(self):
        if self._gemini_client is None and self.gemini_api_key and self.gemini_api_key != "your_gemini_api_key_here":
            from google import genai
            self._gemini_client = genai.Client(api_key=self.gemini_api_key)
        return self._gemini_client

    def ocr_page(self, page: pymupdf.Page) -> str:
        """Render a PDF page to a grayscale image and run OCR with minimal memory footprint."""
        pix = page.get_pixmap(dpi=self.dpi, colorspace=pymupdf.csGRAY)
        try:
            img_bytes = pix.tobytes("png")
        finally:
            del pix

        use_tesseract = self.provider == "tesseract" or (
            self.provider == "auto" and self._tesseract_available
        )
        if use_tesseract:
            if not self._tesseract_available:
                self.logger.warning("OCR_PROVIDER=tesseract requested, but 'tesseract' binary not found.")
                return ""
            try:
                import pytesseract

                with Image.open(io.BytesIO(img_bytes)) as img:
                    text = pytesseract.image_to_string(
                        img,
                        lang=self.language,
                        config="--oem 1 --psm 6",
                    )
                    return (text or "").strip()
            except Exception as exc:
                self.logger.warning("Tesseract OCR failed on page %d: %s", page.number + 1, exc)
                if self.provider == "tesseract":
                    return ""

        use_gemini = self.provider == "gemini" or self.provider == "auto"
        if use_gemini:
            client = self._get_gemini_client()
            if client is not None:
                try:
                    from google.genai import types

                    resp = client.models.generate_content(
                        model=self.gemini_model,
                        contents=[
                            (
                                "Transcribe ALL readable text from this scanned banking policy/directive page "
                                "verbatim in reading order. Preserve section/article headings and numbers on their "
                                "own lines. Do not summarize or add commentary."
                            ),
                            types.Part.from_bytes(data=img_bytes, mime_type="image/png"),
                        ],
                        config=types.GenerateContentConfig(temperature=0.0, max_output_tokens=4096),
                    )
                    return (resp.text or "").strip()
                except Exception as exc:
                    self.logger.warning("Gemini Vision OCR failed on page %d: %s", page.number + 1, exc)

        return ""


def compute_file_hash(file_path: Path) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def _load_catalog(kb_dir: Path) -> dict[str, str]:
    """Optional catalog.json mapping filename -> human-friendly Document Title."""
    catalog_path = kb_dir / "catalog.json"
    if not catalog_path.exists():
        return {}
    try:
        data = json.loads(catalog_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items()}
    except Exception:
        pass
    return {}


def _clean_filename_title(filename: str) -> str:
    stem = Path(filename).stem
    cleaned = re.sub(r"[_\.]+", " ", stem)
    cleaned = re.sub(r"\s*-\s*", " ", cleaned)
    # Remove trailing duplicate download markers like "(1)" or trailing lone " 1"
    cleaned = re.sub(r"\s*(?:\(\d+\)|\b[1-9]\b)\s*$", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or filename


_DOC_TITLE_KEYWORDS_RE = re.compile(
    r"\b(?:procedure|policy|guideline|directive|manual|circular|regulation|framework|standard|charter|code|sop|nbe)\b",
    re.I,
)
_EDITION_OR_NUMBER_RE = re.compile(
    r"(?:\b(?:edition|ed\.|version|rev|revision|directive\s+no|circular\s+no|sbb|mfi|nbe)\b|\((?:first|second|third|fourth|\d+(?:st|nd|rd|th))\s+edition\))",
    re.I,
)


def _strip_ocr_edge_noise(line: str) -> str:
    # Strip stray OCR border/logo symbols or isolated single-char OCR artifacts (e.g. "i Fund...") at line start/end
    cleaned = re.sub(r"^[\|\[\]\{\}\\/“”\"'`~*·•\-_=+£$€0-9\s]{1,8}(?=[A-Za-z])", "", line).strip()
    cleaned = re.sub(r"^(?:[iljILJ]|[a-z])\s+(?=[A-Z][a-z]{2,})", "", cleaned).strip()
    cleaned = re.sub(r"\s*[\|\[\]\{\}\\/~*·•_£$€:;\-]+$", "", cleaned).strip()
    cleaned = re.sub(r"\s*-\s*:\s*", " - ", cleaned)
    return re.sub(r"\s+", " ", cleaned)


def _is_clean_title_line(line: str) -> bool:
    if not line or len(line) < 10 or len(line) > 130:
        return False
    if line.lower().startswith(("page ", "table of contents", "confidential")):
        return False
    alpha = sum(c.isalpha() for c in line)
    if alpha < 8:
        return False
    ratio = alpha / len(line)
    if ratio < 0.62:
        return False
    words = [w for w in re.findall(r"[A-Za-z]{3,}", line)]
    if len(words) < 2:
        return False
    return True


def _detect_title_from_text(
    filename: str,
    first_page_text: str,
    catalog: dict[str, str] | None = None,
    meta_title: str = "",
) -> str:
    cat = catalog or {}
    if filename in cat and cat[filename].strip():
        return cat[filename].strip()

    cleaned_meta = re.sub(r"\s+", " ", meta_title or "").strip()
    if (
        cleaned_meta
        and len(cleaned_meta) >= 8
        and not any(g in cleaned_meta.lower() for g in _GENERIC_TITLES)
        and not cleaned_meta.lower().endswith((".docx", ".doc", ".pdf"))
        and _is_clean_title_line(cleaned_meta)
    ):
        return cleaned_meta[:160]

    if filename.lower().endswith((".xlsx", ".xls", ".xlsm", ".csv")):
        return _clean_filename_title(filename)

    if first_page_text.strip():
        raw_lines = [re.sub(r"\s+", " ", ln).strip() for ln in first_page_text.splitlines()]
        clean_lines = [_strip_ocr_edge_noise(ln) for ln in raw_lines if ln]
        clean_lines = [
            ln for ln in clean_lines
            if ln and len(ln) >= 4 and not ln.startswith(("Sheet:", "Columns:")) and "|" not in ln
        ]

        # Pass 1: prefer lines explicitly naming a Procedure / Policy / Guideline / NBE Directive
        for idx, ln in enumerate(clean_lines[:20]):
            if _is_clean_title_line(ln) and _DOC_TITLE_KEYWORDS_RE.search(ln):
                title = ln
                # Include preceding line if title was split across two cover lines (e.g. "... ALLOCATION" + "AND PRIORITIZATION GUIDELINE")
                if idx > 0 and _is_clean_title_line(clean_lines[idx - 1]):
                    prev = clean_lines[idx - 1]
                    if (
                        (prev.isupper() and title.isupper())
                        or title.lower().startswith(("and ", "of ", "for ", "guideline", "procedure", "policy", "directive"))
                    ) and len(f"{prev} {title}") <= 150:
                        title = f"{prev} {title}"
                # Join continuation line (e.g. "AND PRIORITIZATION GUIDELINE" or "(Second Edition)")
                if idx + 1 < len(clean_lines):
                    nxt = clean_lines[idx + 1]
                    if _is_clean_title_line(nxt) or _EDITION_OR_NUMBER_RE.search(nxt):
                        if not re.match(r"^(?:effective|date|page|prepared|approved|confidential)\b", nxt, re.I):
                            sep = " " if (title.isupper() and nxt.isupper()) or nxt.startswith("(") else " - "
                            if len(f"{title}{sep}{nxt}") <= 150:
                                title = f"{title}{sep}{nxt}"
                # Also append edition/date line if at idx + 2
                if idx + 2 < len(clean_lines) and _EDITION_OR_NUMBER_RE.search(clean_lines[idx + 2]):
                    ed = clean_lines[idx + 2]
                    if ed not in title and len(f"{title} {ed}") <= 160:
                        title = f"{title} {ed}"
                return title[:160]

        # Pass 2: first clean, high-alpha line on page 1
        for idx, ln in enumerate(clean_lines[:15]):
            if _is_clean_title_line(ln):
                if idx + 1 < len(clean_lines) and _is_clean_title_line(clean_lines[idx + 1]) and len(ln) < 55:
                    combined = f"{ln} {clean_lines[idx + 1]}"
                    if len(combined) <= 150:
                        return combined
                return ln[:150]

    return _clean_filename_title(filename)


def _detect_doc_title(
    doc: pymupdf.Document,
    filename: str,
    catalog: dict[str, str],
    first_page_text: str = "",
) -> str:
    meta_title = (doc.metadata or {}).get("title", "") or ""
    page1_txt = first_page_text or (doc[0].get_text("text") if len(doc) > 0 else "") or ""
    return _detect_title_from_text(
        filename=filename,
        first_page_text=page1_txt,
        catalog=catalog,
        meta_title=meta_title,
    )


def is_heading_line(line: str) -> bool:
    """Heuristically detect policy/directive section, article, or clause headings."""
    s = line.strip()
    if not s or len(s) < 4 or len(s) > 120:
        return False
    if s.endswith(".") and not _EXPLICIT_HEADING_RE.match(s):
        return False
    if _EXPLICIT_HEADING_RE.match(s):
        return True
    if _NUMBERED_HEADING_RE.match(s) or _TOP_NUMBERED_HEADING_RE.match(s):
        return True
    if _ALLCAPS_HEADING_RE.match(s) and any(c.isalpha() for c in s) and len(s.split()) <= 12:
        return True
    return False


def _clean_page_lines(raw_text: str) -> list[str]:
    lines: list[str] = []
    for raw_line in raw_text.splitlines():
        cleaned = re.sub(r"[ \t]+", " ", raw_line).strip()
        if not cleaned:
            lines.append("")
            continue
        if re.match(r"^(?:page\s+\d+(?:\s+of\s+\d+)?|-\s*\d+\s*-|\d+\s*/\s*\d+)$", cleaned, re.I):
            continue
        lines.append(cleaned)
    return lines


def _split_text_with_overlap(text: str, max_chars: int, overlap_chars: int) -> list[str]:
    """Split text into chunks up to max_chars trying to break at sentence/line boundaries."""
    text = text.strip()
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]

    chunks: list[str] = []
    start = 0
    n = len(text)

    while start < n:
        end = min(start + max_chars, n)
        if end < n:
            window = text[start:end]
            split_pos = window.rfind("\n")
            if split_pos < int(max_chars * 0.45):
                split_pos = window.rfind(". ")
                if split_pos != -1:
                    split_pos += 1
            if split_pos < int(max_chars * 0.45):
                split_pos = window.rfind(" ")
            if split_pos > 0:
                end = start + split_pos

        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)

        if end >= n:
            break
        next_start = max(end - overlap_chars, start + 1)
        if next_start > start and next_start < n and text[next_start - 1] not in (" ", "\n"):
            space_idx = text.find(" ", next_start)
            if space_idx != -1 and space_idx < end:
                next_start = space_idx + 1
        start = next_start

    return chunks


def build_processed_pdf_from_pages(
    filename: str,
    page_texts: list[str],
    file_hash: str,
    doc_title: str = "",
    chunk_size_chars: int = 1000,
    chunk_overlap_chars: int = 150,
    ocr_pages: list[int] | None = None,
    ocr_warning_pages: list[int] | None = None,
    catalog: dict[str, str] | None = None,
    meta_title: str = "",
) -> ProcessedPdf:
    """Build section- and page-accurate chunks from pre-extracted page texts (e.g., Browser OCR)."""
    total_pages = len(page_texts)
    first_page_text = page_texts[0] if page_texts else ""
    resolved_title = (doc_title or "").strip() or _detect_title_from_text(
        filename=filename,
        first_page_text=first_page_text,
        catalog=catalog,
        meta_title=meta_title,
    )

    chunks: list[PdfChunk] = []
    active_heading = "General / Document Overview"
    global_chunk_idx = 0
    warn_pages = list(ocr_warning_pages) if ocr_warning_pages is not None else []

    for page_idx, raw_text in enumerate(page_texts):
        page_num = page_idx + 1
        stripped = (raw_text or "").strip()
        if len(stripped) < 20 and ocr_warning_pages is None:
            warn_pages.append(page_num)
        if not stripped:
            continue

        lines = _clean_page_lines(stripped)
        segments: list[tuple[str, list[str]]] = []
        current_lines: list[str] = []
        current_heading = active_heading

        for line in lines:
            if is_heading_line(line):
                if any(ln.strip() for ln in current_lines):
                    segments.append((current_heading, current_lines))
                    current_lines = []
                current_heading = line.strip()
                active_heading = current_heading
                current_lines.append(line.strip())
            else:
                current_lines.append(line)

        if any(ln.strip() for ln in current_lines):
            segments.append((current_heading, current_lines))

        for seg_heading, seg_lines in segments:
            seg_text = "\n".join(seg_lines)
            seg_text = re.sub(r"\n{3,}", "\n\n", seg_text).strip()
            if not seg_text:
                continue
            for piece in _split_text_with_overlap(seg_text, chunk_size_chars, chunk_overlap_chars):
                chunks.append(
                    PdfChunk(
                        doc_title=resolved_title,
                        filename=filename,
                        page_number=page_num,
                        section_heading=seg_heading,
                        chunk_index=global_chunk_idx,
                        content=piece,
                    )
                )
                global_chunk_idx += 1

    return ProcessedPdf(
        filename=filename,
        doc_title=resolved_title,
        file_hash=file_hash,
        total_pages=total_pages,
        chunks=chunks,
        ocr_pages=list(ocr_pages or []),
        ocr_warning_pages=warn_pages,
    )


def process_pdf(
    pdf_path: Path,
    chunk_size_chars: int = 1000,
    chunk_overlap_chars: int = 150,
    catalog: dict[str, str] | None = None,
    ocr_engine: PdfOcrEngine | None = None,
    ocr_callback: Callable[[pymupdf.Page], str] | None = None,
    display_filename: str | None = None,
    progress_callback: Callable[[int, int, int], None] | None = None,
) -> ProcessedPdf:
    """Extract text (with automatic OCR for scanned pages) preserving exact page numbers & headings."""
    filename = display_filename or pdf_path.name
    file_hash = compute_file_hash(pdf_path)
    cat = catalog if catalog is not None else _load_catalog(pdf_path.parent)
    ocr_fn = ocr_callback or (ocr_engine.ocr_page if ocr_engine else None)

    doc = pymupdf.open(pdf_path)
    try:
        total_pages = len(doc)
        meta_title = (doc.metadata or {}).get("title", "") or ""
        page_texts: list[str] = []
        ocr_pages: list[int] = []
        ocr_warning_pages: list[int] = []

        for page_idx in range(total_pages):
            page_num = page_idx + 1
            page = doc[page_idx]
            raw_text = (page.get_text("text") or "").strip()

            if len(raw_text) < 25 and ocr_fn is not None:
                ocr_text = (ocr_fn(page) or "").strip()
                if len(ocr_text) >= 20:
                    raw_text = ocr_text
                    ocr_pages.append(page_num)

            if len(raw_text) < 20:
                ocr_warning_pages.append(page_num)

            page_texts.append(raw_text)
            if progress_callback is not None:
                try:
                    progress_callback(page_num, total_pages, len(ocr_pages))
                except Exception:
                    pass
            if page_num % 5 == 0:
                gc.collect()

        return build_processed_pdf_from_pages(
            filename=filename,
            page_texts=page_texts,
            file_hash=file_hash,
            chunk_size_chars=chunk_size_chars,
            chunk_overlap_chars=chunk_overlap_chars,
            ocr_pages=ocr_pages,
            ocr_warning_pages=ocr_warning_pages,
            catalog=cat,
            meta_title=meta_title,
        )
    finally:
        doc.close()


def _paginate_blocks(blocks: list[str], max_chars_per_page: int = 2400) -> list[str]:
    pages: list[str] = []
    buf: list[str] = []
    cur_len = 0
    for b in blocks:
        b = (b or "").strip()
        if not b:
            continue
        if buf and cur_len + len(b) + 2 > max_chars_per_page:
            pages.append("\n\n".join(buf))
            buf = [b]
            cur_len = len(b)
        else:
            buf.append(b)
            cur_len += len(b) + 2
    if buf:
        pages.append("\n\n".join(buf))
    return pages or [""]


def _extract_docx_pages(doc_path: Path) -> tuple[list[str], str]:
    from docx import Document
    from docx.oxml.table import CT_Tbl
    from docx.oxml.text.paragraph import CT_P
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(str(doc_path))
    meta_title = (doc.core_properties.title or "").strip() if doc.core_properties else ""
    blocks: list[str] = []
    for child in doc.element.body.iterchildren():
        if isinstance(child, CT_P):
            p = Paragraph(child, doc)
            txt = " ".join((p.text or "").split()).strip()
            if not txt:
                continue
            style_name = (p.style.name or "").lower() if p.style else ""
            if "heading" in style_name or "title" in style_name:
                blocks.append(txt.upper() if len(txt) <= 80 and txt.islower() else txt)
            else:
                blocks.append(txt)
        elif isinstance(child, CT_Tbl):
            tbl = Table(child, doc)
            row_lines: list[str] = []
            for r in tbl.rows:
                cells = [" ".join((c.text or "").split()).strip() for c in r.cells]
                if any(cells):
                    row_lines.append(" | ".join(cells))
            if row_lines:
                blocks.append("\n".join(row_lines))

    return _paginate_blocks(blocks), meta_title


def _rows_to_structured_pages(sheet_name: str, rows: list[list[str]], rows_per_page: int = 35) -> list[str]:
    cleaned_rows = [[(" ".join(str(c or "").split())).strip() for c in r] for r in rows]
    non_empty = [r for r in cleaned_rows if any(r)]
    if not non_empty:
        return []
    header_row = non_empty[0]
    header_line = " | ".join(h for h in header_row if h) or " | ".join(header_row)
    data_rows = non_empty[1:] if len(non_empty) > 1 else []
    if not data_rows:
        return [f"Sheet: {sheet_name}\nColumns: {header_line}"]

    pages: list[str] = []
    for i in range(0, len(data_rows), rows_per_page):
        batch = data_rows[i : i + rows_per_page]
        lines = [f"Sheet: {sheet_name}", f"Columns: {header_line}"]
        for r in batch:
            # Trim trailing empty cells for compactness
            trimmed = list(r)
            while trimmed and not trimmed[-1]:
                trimmed.pop()
            if trimmed:
                lines.append(" | ".join(trimmed))
        pages.append("\n".join(lines))
    return pages


def _extract_xlsx_pages(doc_path: Path) -> list[str]:
    from openpyxl import load_workbook

    wb = load_workbook(filename=str(doc_path), read_only=True, data_only=True)
    all_pages: list[str] = []
    try:
        for ws in wb.worksheets:
            raw_rows = [
                [("" if v is None else str(v)) for v in row]
                for row in ws.iter_rows(values_only=True)
            ]
            all_pages.extend(_rows_to_structured_pages(ws.title, raw_rows))
    finally:
        wb.close()
    return all_pages or [""]


def _extract_csv_pages(doc_path: Path) -> list[str]:
    raw_text = doc_path.read_text(encoding="utf-8-sig", errors="replace")
    reader = csv.reader(io.StringIO(raw_text))
    rows = [list(r) for r in reader]
    return _rows_to_structured_pages(doc_path.stem, rows) or [""]


def _extract_text_pages(doc_path: Path) -> list[str]:
    raw_text = doc_path.read_text(encoding="utf-8-sig", errors="replace")
    blocks = [b.strip() for b in re.split(r"\n\s*\n", raw_text) if b.strip()]
    return _paginate_blocks(blocks)


def process_document(
    doc_path: Path,
    chunk_size_chars: int = 1000,
    chunk_overlap_chars: int = 150,
    catalog: dict[str, str] | None = None,
    ocr_engine: PdfOcrEngine | None = None,
    ocr_callback: Callable[[pymupdf.Page], str] | None = None,
    display_filename: str | None = None,
    progress_callback: Callable[[int, int, int], None] | None = None,
) -> ProcessedPdf:
    """Extract structured chunks from PDF, Word (.docx), Excel (.xlsx/.xlsm), CSV (.csv), or Text (.txt/.md)."""
    ext = doc_path.suffix.lower()
    if ext == ".pdf":
        return process_pdf(
            doc_path,
            chunk_size_chars=chunk_size_chars,
            chunk_overlap_chars=chunk_overlap_chars,
            catalog=catalog,
            ocr_engine=ocr_engine,
            ocr_callback=ocr_callback,
            display_filename=display_filename,
            progress_callback=progress_callback,
        )

    filename = display_filename or doc_path.name
    file_hash = compute_file_hash(doc_path)
    cat = catalog if catalog is not None else _load_catalog(doc_path.parent)
    meta_title = ""

    if ext == ".docx":
        page_texts, meta_title = _extract_docx_pages(doc_path)
    elif ext in (".xlsx", ".xlsm"):
        page_texts = _extract_xlsx_pages(doc_path)
    elif ext == ".csv":
        page_texts = _extract_csv_pages(doc_path)
    elif ext in (".txt", ".md"):
        page_texts = _extract_text_pages(doc_path)
    else:
        raise ValueError(f"Unsupported document format: {ext}")

    total_pages = len(page_texts)
    if progress_callback is not None and total_pages > 0:
        try:
            progress_callback(total_pages, total_pages, 0)
        except Exception:
            pass

    return build_processed_pdf_from_pages(
        filename=filename,
        page_texts=page_texts,
        file_hash=file_hash,
        chunk_size_chars=chunk_size_chars,
        chunk_overlap_chars=chunk_overlap_chars,
        ocr_pages=[],
        ocr_warning_pages=[],
        catalog=cat,
        meta_title=meta_title,
    )
