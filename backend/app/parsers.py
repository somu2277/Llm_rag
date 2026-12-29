"""Local parsers. Every chunk carries a source locator."""
from dataclasses import dataclass
from pathlib import Path
import csv
import io
import re
import os,shutil,subprocess,tempfile

MAX_BYTES = 20 * 1024 * 1024
MAX_ROWS = 10_000
MAX_PAGES = 500
MAX_EXTRACTED_CHARS = 5_000_000
SUPPORTED = {".txt", ".md", ".csv", ".pdf", ".docx", ".xlsx"}

@dataclass(frozen=True)
class Segment:
    text: str
    locator: str


def extract(path: Path, raw: bytes) -> list[Segment]:
    ext = path.suffix.lower()
    if ext not in SUPPORTED:
        raise ValueError(f"Unsupported file type: {ext}")
    if len(raw) > MAX_BYTES:
        raise ValueError("File exceeds demo size limit.")
    segments = []
    if ext in {".txt", ".md"}:
        for i, line in enumerate(raw.decode("utf-8-sig").splitlines(), 1):
            if line.strip():
                segments.append(Segment(line.strip(), f"Line {i}"))
    elif ext == ".csv":
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig")))
        headers = next(reader, [])
        if not headers:
            raise ValueError("CSV header is missing.")
        for row_no, row in enumerate(reader, 2):
            if row_no > MAX_ROWS + 1:
                raise ValueError("CSV row limit exceeded.")
            if len(row) != len(headers):
                raise ValueError(f"CSV column count mismatch at row {row_no}.")
            text = "; ".join(f"{key}: {value}" for key, value in zip(headers, row))
            if any(value.strip() for value in row):
                segments.append(Segment(text, f"CSV row {row_no}"))
    elif ext == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted:
            raise ValueError("Encrypted PDFs are not supported.")
        if len(reader.pages) > MAX_PAGES:
            raise ValueError("PDF page limit exceeded.")
        for i, page in enumerate(reader.pages, 1):
            text = page.extract_text() or ""
            if not text.strip():
                text = ocr_pdf_page(raw,i-1)
            if text.strip():
                segments.append(Segment(text.strip(), f"Page {i}"))
        try:
            from .intelligence import pdf_tables,indexed_table_segments
            segments.extend(Segment(text,locator) for text,locator in indexed_table_segments(pdf_tables(raw)))
        except Exception:
            # Text/OCR remains useful if the optional table parser cannot handle this layout.
            pass
    elif ext == ".docx":
        _check_office_archive(raw)
        from docx import Document
        document = Document(io.BytesIO(raw))
        for i, paragraph in enumerate(document.paragraphs, 1):
            if paragraph.text.strip():
                segments.append(Segment(paragraph.text.strip(), f"Paragraph {i}"))
        for ti, table in enumerate(document.tables, 1):
            for ri, row in enumerate(table.rows, 1):
                text = " | ".join(cell.text for cell in row.cells)
                if text.strip(" |"):
                    segments.append(Segment(text, f"Table {ti}, row {ri}"))
    elif ext == ".xlsx":
        _check_office_archive(raw)
        from openpyxl import load_workbook
        book = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        try:
            total_rows = 0
            for sheet in book.worksheets:
                if sheet.max_column and sheet.max_column > 200:
                    raise ValueError("Worksheet column limit exceeded.")
                rows = sheet.iter_rows(values_only=True)
                headers = next(rows, ())
                for i, row in enumerate(rows, 2):
                    total_rows += 1
                    if total_rows > MAX_ROWS:
                        raise ValueError("Workbook row limit exceeded.")
                    if not any(value is not None for value in row):
                        continue
                    values = [f"{str(headers[j]) if j < len(headers) and headers[j] is not None else 'Column ' + str(j+1)}: {value}" for j, value in enumerate(row) if value is not None]
                    segments.append(Segment("; ".join(values), f"Sheet {sheet.title}, row {i}"))
        finally:
            book.close()
    if not segments:
        raise ValueError("No extractable text. Scanned PDFs may require local OCR.")
    if sum(len(seg.text) for seg in segments) > MAX_EXTRACTED_CHARS:
        raise ValueError("Extracted text exceeds demo limit.")
    return segments


def ocr_pdf_page(raw,index):
    binary=os.environ.get("VAULT_TESSERACT") or shutil.which("tesseract")
    if not binary:raise ValueError("Image-only PDF page. Install local Tesseract OCR, then re-upload.")
    import pypdfium2 as pdfium
    doc=pdfium.PdfDocument(raw)
    page=doc[index]
    try:
        width,height=page.get_size()
        if width*height>25_000_000:raise ValueError("PDF page too large for safe local OCR.")
        scale=min(2.7,3000/max(width,height))
        bitmap=page.render(scale=scale)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"page.png";bitmap.to_pil().save(path)
            lang=os.environ.get("VAULT_OCR_LANGUAGE","eng")
            if not re.fullmatch(r"[a-zA-Z0-9_+]{1,40}",lang):raise ValueError("Invalid OCR language setting.")
            try:
                r=subprocess.run([binary,str(path),"stdout","-l",lang],check=True,capture_output=True,timeout=30)
            except (subprocess.SubprocessError,OSError):raise ValueError("Local OCR failed. Check Tesseract installation and language files.")
            return r.stdout.decode("utf-8",errors="replace").strip()
    finally:
        page.close();doc.close()

def _check_office_archive(raw: bytes) -> None:
    # OOXML files are ZIP containers. Limit expansion before parser opens them.
    import zipfile
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        infos = archive.infolist()
        if len(infos) > 2000 or sum(item.file_size for item in infos) > 100 * 1024 * 1024:
            raise ValueError("Office archive exceeds safe demo expansion limits.")


def chunks(segments: list[Segment], max_words: int = 300, overlap: int = 30) -> list[Segment]:
    if max_words <= 0 or not 0 <= overlap < max_words:
        raise ValueError("Invalid chunk settings.")
    result = []
    for seg in segments:
        matches = list(re.finditer(r"\S+", seg.text))
        if not matches:
            continue
        start = 0
        while start < len(matches):
            end = min(start + max_words, len(matches))
            # Slice the source instead of reassembling words so the excerpt
            # preserves the original wording and whitespace.
            text = seg.text[matches[start].start():matches[end - 1].end()]
            result.append(Segment(text, seg.locator))
            if end == len(matches):
                break
            start = end - overlap
    return result
