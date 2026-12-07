import csv
import os
import shutil
from io import BytesIO
from pathlib import Path

import pymupdf
import pdfplumber
import pytesseract
import xlrd
from docx import Document as DocxDocument
from openpyxl import load_workbook
from PIL import Image


class DocumentParser:
    """Extract text from supported policy and regulatory document formats."""

    ALLOWED_EXTENSIONS = {"pdf", "docx", "xlsx", "xls", "csv"}

    @classmethod
    def allowed_file(cls, filename):
        """Return whether a filename uses a supported document extension."""
        return Path(filename or "").suffix.lower().lstrip(".") in cls.ALLOWED_EXTENSIONS

    @classmethod
    def extract_text(cls, filepath):
        """Extract text by file type; an empty document returns an empty string."""
        path = Path(filepath)
        if not path.is_file():
            raise FileNotFoundError("The selected document could not be found.")

        extension = path.suffix.lower()
        if extension == ".pdf":
            return cls._parse_pdf(str(path))
        if extension == ".docx":
            return cls._parse_docx(str(path))
        if extension == ".xlsx":
            return cls._parse_xlsx(str(path))
        if extension == ".xls":
            return cls._parse_xls(str(path))
        if extension == ".csv":
            return cls._parse_csv(str(path))
        raise ValueError(f"Unsupported document format: {extension or '(no extension)'}")

    @classmethod
    def _parse_pdf(cls, filepath):
        """Extract selectable PDF text and OCR scanned pages that lack text."""
        page_texts = []
        ocr_enabled = os.getenv("OCR_ENABLED", "true").strip().lower() in {
            "1", "true", "yes", "on"
        }
        tesseract_cmd = os.getenv("TESSERACT_CMD")
        if tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = tesseract_cmd

        try:
            with pymupdf.open(filepath) as pdf:
                for index, page in enumerate(pdf):
                    text = (page.get_text("text") or "").strip()
                    if not text and ocr_enabled:
                        if not shutil.which(pytesseract.pytesseract.tesseract_cmd) and not Path(
                            pytesseract.pytesseract.tesseract_cmd
                        ).is_file():
                            raise RuntimeError(
                                "This PDF contains scanned pages, but the Tesseract OCR "
                                "engine is not installed or configured."
                            )
                        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
                        image = Image.open(BytesIO(pixmap.tobytes("png")))
                        text = pytesseract.image_to_string(
                            image, lang=os.getenv("OCR_LANGUAGE", "eng")
                        ).strip()
                    if text:
                        page_texts.append(f"--- [Page {index + 1}] ---\n{text}")
        except RuntimeError:
            raise
        except Exception as exc:
            # pdfplumber is a secondary text extraction route for PDFs PyMuPDF
            # cannot read. It does not replace OCR for scanned pages.
            try:
                with pdfplumber.open(filepath) as pdf:
                    for index, page in enumerate(pdf.pages):
                        text = (page.extract_text() or "").strip()
                        if text:
                            page_texts.append(f"--- [Page {index + 1}] ---\n{text}")
            except Exception as fallback_exc:
                raise RuntimeError(
                    "The PDF could not be read. Check that it is a valid, "
                    "unpassworded PDF file."
                ) from fallback_exc

        return "\n\n".join(page_texts).strip()

    @staticmethod
    def _parse_docx(filepath):
        """Extract Word paragraphs, tables, headers and footers."""
        doc = DocxDocument(filepath)
        blocks = []

        for paragraph in doc.paragraphs:
            value = paragraph.text.strip()
            if value:
                blocks.append(value)

        for table_index, table in enumerate(doc.tables, start=1):
            blocks.append(f"[Table {table_index}]")
            for row in table.rows:
                values = [cell.text.strip().replace("\n", " ") for cell in row.cells]
                if any(values):
                    blocks.append(" | ".join(values))

        for section_index, section in enumerate(doc.sections, start=1):
            for label, part in (
                ("Header", section.header),
                ("Footer", section.footer),
            ):
                values = [p.text.strip() for p in part.paragraphs if p.text.strip()]
                if values:
                    blocks.append(f"[Section {section_index} {label}]")
                    blocks.extend(values)

        return "\n\n".join(blocks).strip()

    @staticmethod
    def _parse_xlsx(filepath):
        """Extract cell values from every worksheet in an XLSX workbook."""
        workbook = load_workbook(filepath, read_only=True, data_only=True)
        blocks = []
        try:
            for sheet in workbook.worksheets:
                rows = []
                for row in sheet.iter_rows(values_only=True):
                    values = [str(value).strip() if value is not None else "" for value in row]
                    if any(values):
                        rows.append(" | ".join(values))
                if rows:
                    blocks.append(f"[Worksheet: {sheet.title}]\n" + "\n".join(rows))
        finally:
            workbook.close()
        return "\n\n".join(blocks).strip()

    @staticmethod
    def _parse_xls(filepath):
        """Extract cell values from legacy XLS workbooks."""
        workbook = xlrd.open_workbook(filepath, on_demand=True)
        blocks = []
        try:
            for sheet in workbook.sheets():
                rows = []
                for row_index in range(sheet.nrows):
                    values = [
                        str(value).strip() if value is not None else ""
                        for value in sheet.row_values(row_index)
                    ]
                    if any(values):
                        rows.append(" | ".join(values))
                if rows:
                    blocks.append(f"[Worksheet: {sheet.name}]\n" + "\n".join(rows))
        finally:
            workbook.release_resources()
        return "\n\n".join(blocks).strip()

    @staticmethod
    def _parse_csv(filepath):
        """Read CSV content with common Unicode and Windows encoding fallbacks."""
        last_error = None
        for encoding in ("utf-8-sig", "cp1252"):
            try:
                with open(filepath, "r", encoding=encoding, newline="") as stream:
                    rows = [
                        " | ".join(cell.strip() for cell in row)
                        for row in csv.reader(stream)
                    ]
                return "\n".join(row for row in rows if row.strip()).strip()
            except UnicodeDecodeError as exc:
                last_error = exc
        raise ValueError("The CSV file encoding is not supported.") from last_error

    @staticmethod
    def chunk_text(text, chunk_size=1500, chunk_overlap=300):
        """Split extracted text into overlapping word chunks for retrieval."""
        if not text or not text.strip():
            return []
        if chunk_size <= 0 or chunk_overlap < 0 or chunk_overlap >= chunk_size:
            raise ValueError("chunk_size must be positive and greater than chunk_overlap.")

        words = text.split()
        chunks = []
        step = chunk_size - chunk_overlap
        for start in range(0, len(words), step):
            chunk = " ".join(words[start:start + chunk_size])
            if chunk:
                chunks.append(chunk)
        return chunks
