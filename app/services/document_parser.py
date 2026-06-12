import os
import re
import pdfplumber
import PyPDF2
from docx import Document as DocxDocument

class DocumentParser:
    """Core document ingestion and text extraction service."""

    @staticmethod
    def allowed_file(filename):
        """Verifies if the uploaded document has an approved extension type."""
        return '.' in filename and filename.rsplit('.', 1)[1].lower() in {'pdf', 'docx'}

    @classmethod
    def extract_text(cls, filepath):
        """Dispatches files to correct parser based on physical file extension."""
        if not os.path.exists(filepath):
            raise FileNotFoundError(f"Selected file not found: {filepath}")

        ext = filepath.rsplit('.', 1)[1].lower()
        if ext == 'pdf':
            return cls._parse_pdf(filepath)
        elif ext == 'docx':
            return cls._parse_docx(filepath)
        else:
            raise ValueError(f"Unsupported file extension type: .{ext}")

    @classmethod
    def _parse_pdf(cls, filepath):
        """Parses PDF text contents using multiple strategies."""
        extracted_text = []
        
        # ----- Strategy 1: pdfplumber with layout preservation -----
        try:
            with pdfplumber.open(filepath) as pdf:
                for idx, page in enumerate(pdf.pages):
                    # Try normal extraction first
                    text = page.extract_text()
                    if not text:
                        # If normal fails, try extracting words and reconstructing
                        words = page.extract_words(
                            x_tolerance=3,
                            y_tolerance=3,
                            keep_blank_chars=False,
                            use_text_flow=True
                        )
                        if words:
                            # Reconstruct text line by line
                            lines = {}
                            for w in words:
                                y = round(w['top'], 1)
                                lines.setdefault(y, []).append((w['x0'], w['text']))
                            for y in sorted(lines.keys()):
                                line = ' '.join([text for _, text in sorted(lines[y])])
                                if line:
                                    extracted_text.append(f"--- [Page {idx + 1}] ---\n{line}")
                    else:
                        extracted_text.append(f"--- [Page {idx + 1}] ---\n{text}")
            
            combined = "\n\n".join(extracted_text).strip()
            if combined:
                print(f"[PDF] Extracted {len(combined)} characters using pdfplumber")
                return combined
        except Exception as e:
            print(f"[PDF] pdfplumber failed: {e}")

        # ----- Strategy 2: PyPDF2 fallback -----
        try:
            fallback_text = []
            with open(filepath, 'rb') as f:
                reader = PyPDF2.PdfReader(f)
                for idx, page in enumerate(reader.pages):
                    text = page.extract_text()
                    if text and text.strip():
                        fallback_text.append(f"--- [Page {idx + 1}] ---\n{text}")
            combined = "\n\n".join(fallback_text).strip()
            if combined:
                print(f"[PDF] Extracted {len(combined)} characters using PyPDF2")
                return combined
        except Exception as e:
            print(f"[PDF] PyPDF2 failed: {e}")

        # ----- Strategy 3: Raw text heuristic (for simple text-based PDFs) -----
        try:
            with open(filepath, 'rb') as f:
                raw = f.read().decode('latin-1', errors='ignore')
                matches = re.findall(r'\([^)]*\)', raw)
                if matches:
                    text = '\n'.join([m[1:-1] for m in matches if len(m) > 2])
                    if text.strip():
                        print(f"[PDF] Extracted {len(text)} characters using raw text heuristic")
                        return text
        except Exception as e:
            print(f"[PDF] Raw text heuristic failed: {e}")

        raise RuntimeError("Complete system extraction failure on PDF file: No extractable plain-text content discovered inside this PDF representation.")

    @classmethod
    def _parse_docx(cls, filepath):
        """Parses Microsoft Word (.docx) files extracting paragraph blocks."""
        try:
            doc = DocxDocument(filepath)
            paragraphs = []
            
            # Extract standard paragraphs
            para_count = 0
            for p in doc.paragraphs:
                text = p.text.strip()
                if text:
                    paragraphs.append(text)
                    para_count += 1
            
            # Extract table cells
            table_count = 0
            for table in doc.tables:
                for row in table.rows:
                    row_data = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                    if row_data:
                        paragraphs.append("Table Data: " + " | ".join(row_data))
                        table_count += 1
            
            combined_text = "\n\n".join(paragraphs).strip()
            if combined_text:
                print(f"[DOCX] Extracted {len(combined_text)} chars from {para_count} paragraphs and {table_count} table rows")
                return combined_text
            
            # If no text found, check if document has any content at all
            if len(doc.paragraphs) == 0 and len(doc.tables) == 0:
                raise ValueError("Word document appears to be completely empty (no paragraphs or tables).")
            else:
                raise ValueError("Word document contains no extractable plain-text content (only empty or whitespace elements).")
                
        except Exception as e:
            raise RuntimeError(f"Complete system extraction failure on Word (.docx) file: {str(e)}")

    @staticmethod
    def chunk_text(text, chunk_size=1500, chunk_overlap=300):
        """Splits extracted text into overlapping segments for RAG embeddings injection."""
        if not text:
            return []
            
        chunks = []
        words = text.split()
        
        start_idx = 0
        total_words = len(words)
        
        while start_idx < total_words:
            end_idx = min(start_idx + chunk_size, total_words)
            chunk_words = words[start_idx:end_idx]
            chunk_content = " ".join(chunk_words)
            chunks.append(chunk_content)
            start_idx += (chunk_size - chunk_overlap)
            
        return chunks