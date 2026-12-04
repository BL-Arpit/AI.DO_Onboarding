"""Built-in deterministic legal template; no LLM and no uploaded templates."""

import io
import re
from html import escape
from typing import Protocol

from docx import Document
from docx.shared import Inches, Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


class OfferLetterTemplate(Protocol):
    def render(self, context: dict) -> dict[str, bytes]: ...


def substitute(text, context):
    """Only literal allowlisted placeholders, e.g. {{employee.name}}; no eval."""

    def replace(match):
        if match[1] not in context:
            raise ValueError("Unknown offer placeholder.")
        return str(context[match[1]])

    return re.sub(r"\{\{([a-z_]+\.[a-z_]+)\}\}", replace, text)


class BuiltinOfferLetter:
    def render(self, context):
        paragraphs = [
            "{{company.name}}",
            "{{company.address}}",
            "Date: {{offer.date}}    Reference: {{offer.reference}}",
            "To: {{employee.name}}",
            "Subject: Offer of employment - {{job.designation}}",
            "Dear {{employee.name}},",
            "We are pleased to offer you the position of {{job.designation}} in the {{job.department}} department, based at {{job.work_location}}, reporting to {{job.reporting_manager}}.",
            "Your proposed joining date is {{job.joining_date}}. Employment type: {{job.employment_type}}. Probation: {{job.probation}}.",
            "Your compensation is set out below. The amounts and components are those approved by the company; applicable deductions and statutory treatment follow company policy and applicable law.",
            "Working hours: {{job.working_hours}}. Leave policy: {{job.leave_policy}}.",
            "Notice period: {{job.notice_period}}.",
            "Confidentiality and conduct: protect company and client confidential information during and after employment, and comply with the company policies communicated to you and applicable law.",
            "This offer remains open until {{offer.valid_until}}. Please sign and return a copy to indicate acceptance. Any change must be agreed by the company in writing.",
            "Acceptance: I have read and accept the terms of this offer.",
            "Candidate signature: ____________________    Date: ____________________",
            "HR signatory: {{signatory.hr}}    Signature: ____________________",
            "Owner signatory: {{signatory.owner}}    Signature: ____________________",
        ]
        values = [substitute(p, context) for p in paragraphs]
        compensation = context["compensation"]
        document = Document()
        section = document.sections[0]
        section.top_margin = Inches(0.65)
        section.bottom_margin = Inches(0.65)
        normal = document.styles["Normal"]
        normal.font.name = "Calibri"
        normal.font.size = Pt(10)
        for index, text in enumerate(values):
            p = document.add_paragraph(text)
            if index == 0:
                for run in p.runs:
                    run.bold = True
                    run.font.size = Pt(21)
                    run.font.color.rgb = RGBColor.from_string("17385B")
            if index == 8:
                table = document.add_table(rows=1, cols=2)
                table.style = "Light Shading Accent 1"
                table.rows[0].cells[0].text = "Compensation component"
                table.rows[0].cells[1].text = "Annual amount (" + context["currency"] + ")"
                for label, amount in compensation:
                    cells = table.add_row().cells
                    cells[0].text = label
                    cells[1].text = amount
        docx = io.BytesIO()
        document.save(docx)
        pdf = io.BytesIO()
        styles = getSampleStyleSheet()
        styles["Normal"].fontSize = 10
        styles["Normal"].leading = 14
        story = []
        for index, text in enumerate(values):
            story.extend(
                [
                    Paragraph(
                        escape(text).replace("\n", "<br/>"),
                        styles["Title"] if index == 0 else styles["Normal"],
                    ),
                    Spacer(1, 8),
                ]
            )
            if index == 8:
                rows = [
                    [
                        Paragraph("Compensation component", styles["Normal"]),
                        Paragraph(
                            "Annual amount (" + escape(context["currency"]) + ")", styles["Normal"]
                        ),
                    ]
                ]
                rows += [
                    [
                        Paragraph(escape(label), styles["Normal"]),
                        Paragraph(escape(amount), styles["Normal"]),
                    ]
                    for label, amount in compensation
                ]
                table = Table(rows, colWidths=[3.7 * inch, 2.3 * inch])
                table.setStyle(
                    TableStyle(
                        [
                            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E9EFF6")),
                            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                            ("VALIGN", (0, 0), (-1, -1), "TOP"),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                        ]
                    )
                )
                story.extend([table, Spacer(1, 10)])
        SimpleDocTemplate(
            pdf,
            rightMargin=0.7 * inch,
            leftMargin=0.7 * inch,
            topMargin=0.55 * inch,
            bottomMargin=0.55 * inch,
            title="Offer of employment",
        ).build(story)
        return {"docx": docx.getvalue(), "pdf": pdf.getvalue()}
