import io
from datetime import datetime
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, KeepTogether
)
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.pdfgen import canvas

class NumberedCanvas(canvas.Canvas):
    """Custom canvas that performs two-pass calculations to draw 'Page X of Y' page numbers and disclaimers."""
    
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
            self.draw_page_decorations(num_pages)
            super().showPage()
        super().save()

    def draw_page_decorations(self, page_count):
        self.saveState()
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.HexColor("#4B5563")) # Gray-600
        
        # Draw a line separating content from the footer
        self.setStrokeColor(colors.HexColor("#E5E7EB")) # Gray-200
        self.setLineWidth(0.5)
        self.line(54, 45, 558, 45) # 0.75 in margins
        
        # Legal audit disclaimer and page information
        disclaimer = "Edo Compliance Copilot | Automated Privacy Audit Disclaimer: Provided for educational reference only. Consult certified lawyers for official legal reviews."
        page_info = f"Page {self._pageNumber} of {page_count}"
        
        # Draw footer texts
        self.drawString(54, 30, disclaimer)
        self.drawRightString(558, 30, page_info)
        self.restoreState()


class PDFGenerator:
    """Generates print-ready Compliance reports programmatically using ReportLab."""

    @staticmethod
    def get_priority_color(priority_str):
        """Returns semantic ReportLab colors matching risk priority strings."""
        priority = priority_str.lower()
        if 'critical' in priority:
            return colors.HexColor("#DC2626")  # Red
        elif 'high' in priority:
            return colors.HexColor("#EA580C")  # Orange
        elif 'medium' in priority:
            return colors.HexColor("#D97706")  # Amber/Yellow
        else:
            return colors.HexColor("#16A34A")  # Green

    @classmethod
    def generate_audit_pdf(cls, organization, document_name, framework_name, compliance_score, findings):
        """Builds a beautifully styled Letter-sized PDF audit report and returns the binary stream buffer."""
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=letter,
            rightMargin=54,
            leftMargin=54,
            topMargin=54,
            bottomMargin=60
        )

        styles = getSampleStyleSheet()
        
        # Define high-quality clean custom styles
        title_style = ParagraphStyle(
            'ReportTitle',
            parent=styles['Heading1'],
            fontName='Helvetica-Bold',
            fontSize=22,
            leading=26,
            textColor=colors.HexColor("#1E3A8A"), # Deep Blue
            spaceAfter=6
        )
        subtitle_style = ParagraphStyle(
            'ReportSubtitle',
            parent=styles['Normal'],
            fontName='Helvetica',
            fontSize=10,
            leading=14,
            textColor=colors.HexColor("#4B5563"), # Gray-600
            spaceAfter=15
        )
        section_heading = ParagraphStyle(
            'SectionHeading',
            parent=styles['Heading2'],
            fontName='Helvetica-Bold',
            fontSize=14,
            leading=18,
            textColor=colors.HexColor("#0F172A"), # Slate-900
            spaceBefore=14,
            spaceAfter=8,
            keepWithNext=True
        )
        meta_label = ParagraphStyle(
            'MetaLabel',
            parent=styles['Normal'],
            fontName='Helvetica-Bold',
            fontSize=10,
            textColor=colors.HexColor("#1F2937") # Gray-800
        )
        meta_val = ParagraphStyle(
            'MetaVal',
            parent=styles['Normal'],
            fontName='Helvetica',
            fontSize=10,
            textColor=colors.HexColor("#4B5563") # Gray-600
        )
        body_text_style = ParagraphStyle(
            'ReportBody',
            parent=styles['Normal'],
            fontName='Helvetica',
            fontSize=9.5,
            leading=13.5,
            textColor=colors.HexColor("#334155") # Slate-700
        )
        finding_lbl_style = ParagraphStyle(
            'FindingLabel',
            parent=styles['Normal'],
            fontName='Helvetica-Bold',
            fontSize=9,
            leading=12,
            textColor=colors.HexColor("#1F2937")
        )
        score_gauge_style = ParagraphStyle(
            'ScoreGauge',
            parent=styles['Normal'],
            fontName='Helvetica-Bold',
            fontSize=34,
            leading=38,
            textColor=colors.HexColor("#2563EB"), # Royal Blue
            alignment=1 # Center
        )

        elements = []

        # --- HEADER SECTION ---
        elements.append(Paragraph("EDO COMPLIANCE COPILOT", title_style))
        elements.append(Paragraph(f"Official Compliance Gap Analysis & Audit Report", subtitle_style))
        
        # Metadata Card Layout
        frameworks_mapped = {
            "edo_digital": "Edo State Digital Policy Framework",
            "ndpa_2023": "Nigeria Data Protection Act (NDPA) 2023",
            "ndpr_2019": "Nigeria Data Protection Regulation (NDPR) 2019"
        }
        full_framework = frameworks_mapped.get(framework_name, framework_name)
        
        meta_data = [
            [
                Paragraph("Organization Name:", meta_label), Paragraph(organization, meta_val),
                Paragraph("Assessment Date:", meta_label), Paragraph(datetime.now().strftime("%B %d, %Y"), meta_val)
            ],
            [
                Paragraph("Policy Document Name:", meta_label), Paragraph(document_name, meta_val),
                Paragraph("Target Framework:", meta_label), Paragraph(full_framework, meta_val)
            ]
        ]
        
        meta_table = Table(meta_data, colWidths=[120, 130, 110, 140])
        meta_table.setStyle(TableStyle([
            ('VALIGN', (0,0), (-1,-1), 'TOP'),
            ('BOTTOMPADDING', (0,0), (-1,-1), 4),
            ('TOPPADDING', (0,0), (-1,-1), 4),
            ('LINEBELOW', (0,-1), (-1,-1), 1, colors.HexColor("#F3F4F6")),
        ]))
        elements.append(meta_table)
        elements.append(Spacer(1, 15))

        # --- SUMMARY & SCORE CALLOUT ---
        score_data = [
            [
                Paragraph(f"<font size='10' color='#4B5563'>COMPLIANCE RATING</font><br/>{compliance_score}%", score_gauge_style),
                Paragraph(
                    "<b>Executive Statement:</b><br/>"
                    "This automated audit represents a delta comparison between the digital guidelines "
                    "or corporate privacy principles extracted from your uploaded file and the legal clauses "
                    "mandated by the selected Nigerian legal framework.<br/>"
                    "Please review the prioritized actions cataloged on the subsequent sections to initiate compliance modifications.",
                    body_text_style
                )
            ]
        ]
        score_table = Table(score_data, colWidths=[130, 370])
        score_table.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,-1), colors.HexColor("#EFF6FF")), # Blue backdrop
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('PADDING', (0,0), (-1,-1), 12),
            ('INNERGRID', (0,0), (-1,-1), 1, colors.HexColor("#DBEAFE")),
            ('BOX', (0,0), (-1,-1), 1.5, colors.HexColor("#BFDBFE")),
        ]))
        elements.append(score_table)
        elements.append(Spacer(1, 20))

        # --- EXECUTIVE GAP MATRIX ---
        elements.append(Paragraph("Executive Compliance GAP Matrix", section_heading))
        
        matrix_header = [
            [
                Paragraph("<b>No.</b>", finding_lbl_style),
                Paragraph("<b>Identified Gap</b>", finding_lbl_style),
                Paragraph("<b>Priority Level</b>", finding_lbl_style),
                Paragraph("<b>Mitigation Cost/Effort</b>", finding_lbl_style)
            ]
        ]
        for idx, finding in enumerate(findings):
            prio = finding.get('priority', 'Medium')
            prio_color = cls.get_priority_color(prio)
            
            prio_cell = Paragraph(f"<font color='{prio_color.hexval()}'><b>{prio}</b></font>", finding_lbl_style)
            gap_summary = finding.get('gap', '')
            if len(gap_summary) > 75:
                gap_summary = gap_summary[:72] + "..."
                
            matrix_header.append([
                Paragraph(str(idx + 1), body_text_style),
                Paragraph(gap_summary, body_text_style),
                prio_cell,
                Paragraph("High" if 'critical' in prio.lower() or 'high' in prio.lower() else "Standard", body_text_style)
            ])
            
        matrix_table = Table(matrix_header, colWidths=[30, 290, 90, 90])
        matrix_table.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,0), colors.HexColor("#F1F5F9")),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor("#CBD5E1")),
            ('PADDING', (0,0), (-1,-1), 7),
        ]))
        elements.append(matrix_table)
        elements.append(Spacer(1, 20))
        elements.append(PageBreak()) # Push detailed items to page 2

        # --- DETAILED Compliance gap analyses ---
        elements.append(Paragraph("Detailed Findings & Remediaries", section_heading))
        
        for idx, finding in enumerate(findings):
            prio = finding.get('priority', 'Medium')
            prio_col = cls.get_priority_color(prio)
            
            finding_blocks = []
            
            # Formulated finding card layout elements
            finding_blocks.append(
                Paragraph(f"<b>GAP #{idx + 1}: {finding.get('gap', 'Compliance discrepancy')}</b>", ParagraphStyle(
                    'TitleStyle', parent=section_heading, fontSize=11, leading=14, textColor=colors.HexColor("#0F172A"), spaceBefore=0
                ))
            )
            
            card_grid = [
                [Paragraph("Legal Checkpoint:", finding_lbl_style), Paragraph(finding.get('requirement', ''), body_text_style)],
                [Paragraph("Current Alignment:", finding_lbl_style), Paragraph(finding.get('current_state', ''), body_text_style)],
                [Paragraph("Details Missing:", finding_lbl_style), Paragraph(finding.get('missing', ''), body_text_style)],
                [Paragraph("Action Plan:", finding_lbl_style), Paragraph(f"<b>Remediation Recipe:</b> {finding.get('action', '')}", body_text_style)],
                [Paragraph("Priority Index:", finding_lbl_style), Paragraph(f"<font color='{prio_col.hexval()}'><b>{prio} Risk</b></font>", finding_lbl_style)]
            ]
            
            card_table = Table(card_grid, colWidths=[100, 400])
            card_table.setStyle(TableStyle([
                ('VALIGN', (0,0), (-1,-1), 'TOP'),
                ('LINEBELOW', (0,0), (-1,-2), 0.5, colors.HexColor("#F1F5F9")),
                ('BACKGROUND', (0,0), (-1,-1), colors.HexColor("#FAFAFA")),
                ('PADDING', (0,0), (-1,-1), 6),
                ('BOX', (0,0), (-1,-1), 1, colors.HexColor("#E2E8F0")),
            ]))
            finding_blocks.append(card_table)
            finding_blocks.append(Spacer(1, 14))
            
            # Keep each item chunk grouped together to prevent awkward page cutoff flows
            elements.append(KeepTogether(finding_blocks))

        # Build Document Programmatically using custom dual-pass Canvas
        doc.build(elements, canvasmaker=NumberedCanvas)
        
        buffer.seek(0)
        return buffer
