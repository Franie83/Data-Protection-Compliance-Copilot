import tempfile
import unittest
from pathlib import Path

from docx import Document
from openpyxl import Workbook

from app.services.document_parser import DocumentParser


class DocumentParserTestCase(unittest.TestCase):
    def test_supported_extensions(self):
        for filename in (
            "policy.pdf",
            "policy.docx",
            "policy.xlsx",
            "policy.xls",
            "policy.csv",
        ):
            with self.subTest(filename=filename):
                self.assertTrue(DocumentParser.allowed_file(filename))

        self.assertFalse(DocumentParser.allowed_file("policy.exe"))
        self.assertFalse(DocumentParser.allowed_file("no-extension"))

    def test_empty_csv_is_valid_empty_content(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "blank.csv"
            path.write_text("", encoding="utf-8")
            self.assertEqual(DocumentParser.extract_text(path), "")

    def test_csv_content_extraction(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "policy.csv"
            path.write_text("Control,Status\nAccess control,Implemented\n", encoding="utf-8")
            extracted = DocumentParser.extract_text(path)
            self.assertIn("Control | Status", extracted)
            self.assertIn("Access control | Implemented", extracted)

    def test_xlsx_content_extraction(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "policy.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "Controls"
            sheet.append(["Control", "Status"])
            sheet.append(["Access control", "Implemented"])
            workbook.save(path)
            workbook.close()

            extracted = DocumentParser.extract_text(path)
            self.assertIn("[Worksheet: Controls]", extracted)
            self.assertIn("Access control | Implemented", extracted)

    def test_docx_paragraph_and_table_extraction(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "policy.docx"
            document = Document()
            document.add_paragraph("External privacy policy")
            table = document.add_table(rows=1, cols=2)
            table.cell(0, 0).text = "Data category"
            table.cell(0, 1).text = "Purpose"
            document.save(path)

            extracted = DocumentParser.extract_text(path)
            self.assertIn("External privacy policy", extracted)
            self.assertIn("Data category | Purpose", extracted)

    def test_empty_text_produces_no_chunks(self):
        self.assertEqual(DocumentParser.chunk_text(""), [])
        self.assertEqual(DocumentParser.chunk_text("   "), [])

    def test_chunk_validation(self):
        with self.assertRaises(ValueError):
            DocumentParser.chunk_text("some words", chunk_size=10, chunk_overlap=10)


if __name__ == "__main__":
    unittest.main()
