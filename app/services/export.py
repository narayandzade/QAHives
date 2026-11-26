from io import BytesIO
from xml.sax.saxutils import escape

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.shared import Inches, Pt, RGBColor
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.services.report import Finding, GroupSummary, Report, ReportRow

BRAND = "QAHives"
BRAND_LINE = f"{BRAND} · Functional QA, automated."
BRAND_HEX = "2447C7"
STATUS_HEX = {
    "passed": "1E8E3E",
    "failed": "D93025",
    "error": "D93025",
    "skipped": "5F6368",
    "flaky": "E37400",
}
HEADER_HEX = "1F2937"
GRID_HEX = "D1D5DB"
STATUS_COLUMN = 5
RESULT_HEADERS = ["Code", "Test", "Expected", "Priority", "Browser", "Status", "Time", "Actual result"]
GROUP_HEADERS = ["Group", "Name", "Total", "Passed", "Failed", "Other"]
FINDING_HEADERS = ["Tests", "Priority", "Affected tests", "Issue"]


def clip(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def status_hex(status: str) -> str:
    return STATUS_HEX.get(status.lower(), "000000")


def summary_pairs(report: Report) -> list[tuple[str, str | int]]:
    return [
        ("Project", report.project_name),
        ("URL", report.project_url),
        ("Environment", report.env),
        ("Trigger", report.trigger),
        ("Run", f"#{report.run_id}"),
        ("Run status", report.status.upper()),
        ("Queued", report.queued_at),
        ("Started", report.started_at),
        ("Finished", report.finished_at),
        ("Duration", report.duration),
        ("Total tests", report.total),
        ("Passed", report.passed),
        ("Failed", report.failed),
        ("Errors", report.errors),
        ("Skipped", report.skipped),
        ("Pass rate", f"{report.pass_rate}%"),
    ]


def result_cells(row: ReportRow, limit: int) -> list[str]:
    return [
        row.code,
        row.title,
        row.expected,
        row.priority,
        row.browser,
        row.status.upper(),
        row.duration,
        clip(row.actual, limit),
    ]


def group_cells(group: GroupSummary) -> list[str | int]:
    return [group.code, group.title, group.total, group.passed, group.failed, group.other]


def finding_cells(finding: Finding, limit: int) -> list[str | int]:
    return [finding.count, finding.priority, ", ".join(finding.codes), clip(finding.message, limit)]


def findings_caption(report: Report) -> str:
    failed = report.failed + report.errors
    return f"{failed} failed test(s) come from {len(report.findings)} distinct issue(s), most important first."


def build_pdf(report: Report) -> bytes:
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
        title=report.filename,
        author=BRAND,
    )
    styles = getSampleStyleSheet()
    cell = ParagraphStyle("cell", parent=styles["BodyText"], fontSize=8, leading=10)
    head = ParagraphStyle("head", parent=cell, textColor=colors.white, fontName="Helvetica-Bold")
    brand = ParagraphStyle(
        "brand",
        parent=styles["BodyText"],
        fontSize=9,
        leading=11,
        fontName="Helvetica-Bold",
        textColor=colors.HexColor(f"#{BRAND_HEX}"),
    )
    grid = colors.HexColor(f"#{GRID_HEX}")
    table_style = [
        ("GRID", (0, 0), (-1, -1), 0.4, grid),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(f"#{HEADER_HEX}")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]

    story = [
        Paragraph(escape(BRAND_LINE), brand),
        Spacer(1, 2 * mm),
        Paragraph(f"QA Test Report: {escape(report.project_name)}", styles["Title"]),
        Spacer(1, 4 * mm),
    ]

    pairs = summary_pairs(report)
    half = (len(pairs) + 1) // 2
    left, right = pairs[:half], pairs[half:]
    summary_rows = []
    for index in range(half):
        label_a, value_a = left[index]
        label_b, value_b = right[index] if index < len(right) else ("", "")
        summary_rows.append(
            [
                Paragraph(f"<b>{escape(label_a)}</b>", cell),
                Paragraph(escape(str(value_a)), cell),
                Paragraph(f"<b>{escape(label_b)}</b>", cell),
                Paragraph(escape(str(value_b)), cell),
            ]
        )
    summary_table = Table(summary_rows, colWidths=[35 * mm, 100 * mm, 35 * mm, 103 * mm])
    summary_table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.4, grid),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F3F4F6")),
                ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#F3F4F6")),
            ]
        )
    )
    story.append(summary_table)

    if report.remark:
        story.append(Spacer(1, 4 * mm))
        story.append(Paragraph("Remark", styles["Heading3"]))
        story.append(Paragraph(escape(report.remark).replace("\n", "<br/>"), styles["BodyText"]))

    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph("Summary by group", styles["Heading3"]))
    group_rows = [[Paragraph(escape(title), head) for title in GROUP_HEADERS]]
    for group in report.groups:
        group_rows.append([Paragraph(escape(str(value)), cell) for value in group_cells(group)])
    group_table = Table(
        group_rows,
        colWidths=[22 * mm, 100 * mm, 25 * mm, 25 * mm, 25 * mm, 25 * mm],
        repeatRows=1,
    )
    group_table.setStyle(TableStyle(table_style))
    story.append(group_table)

    if report.findings:
        story.append(Spacer(1, 4 * mm))
        story.append(Paragraph("Key findings", styles["Heading3"]))
        story.append(Paragraph(escape(findings_caption(report)), styles["BodyText"]))
        story.append(Spacer(1, 2 * mm))
        finding_rows = [[Paragraph(escape(title), head) for title in FINDING_HEADERS]]
        for finding in report.findings:
            finding_rows.append(
                [Paragraph(escape(str(value)), cell) for value in finding_cells(finding, 600)]
            )
        finding_table = Table(
            finding_rows,
            colWidths=[14 * mm, 16 * mm, 62 * mm, 181 * mm],
            repeatRows=1,
        )
        finding_table.setStyle(TableStyle(table_style))
        story.append(finding_table)

    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph("Test results", styles["Heading3"]))
    result_rows = [[Paragraph(escape(title), head) for title in RESULT_HEADERS]]
    for row in report.rows:
        cells = []
        for index, value in enumerate(result_cells(row, 600)):
            if index == STATUS_COLUMN:
                cells.append(
                    Paragraph(f'<font color="#{status_hex(value)}"><b>{escape(value)}</b></font>', cell)
                )
            else:
                cells.append(Paragraph(escape(value), cell))
        result_rows.append(cells)
    result_table = Table(
        result_rows,
        colWidths=[16 * mm, 46 * mm, 50 * mm, 12 * mm, 18 * mm, 18 * mm, 12 * mm, 101 * mm],
        repeatRows=1,
    )
    result_table.setStyle(TableStyle(table_style))
    story.append(result_table)

    document.build(story)
    return buffer.getvalue()


def add_docx_table(document, headers, rows, status_index=None, size=8):
    table = document.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    for index, title in enumerate(headers):
        target = table.rows[0].cells[index]
        target.text = ""
        run = target.paragraphs[0].add_run(title)
        run.bold = True
        run.font.size = Pt(size)
    for row in rows:
        cells = table.add_row().cells
        for index, value in enumerate(row):
            cells[index].text = ""
            run = cells[index].paragraphs[0].add_run(str(value))
            run.font.size = Pt(size)
            if index == status_index:
                run.bold = True
                run.font.color.rgb = RGBColor.from_string(status_hex(str(value)))
    return table


def build_docx(report: Report) -> bytes:
    document = Document()
    section = document.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = section.page_height, section.page_width
    for side in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(section, side, Inches(0.6))

    document.add_heading(f"QA Test Report: {report.project_name}", 0)

    brand_run = document.add_paragraph().add_run(BRAND_LINE)
    brand_run.bold = True
    brand_run.font.size = Pt(10)
    brand_run.font.color.rgb = RGBColor.from_string(BRAND_HEX)

    summary = document.add_table(rows=0, cols=2)
    summary.style = "Table Grid"
    for label, value in summary_pairs(report):
        cells = summary.add_row().cells
        cells[0].text = ""
        label_run = cells[0].paragraphs[0].add_run(label)
        label_run.bold = True
        label_run.font.size = Pt(9)
        cells[1].text = ""
        cells[1].paragraphs[0].add_run(str(value)).font.size = Pt(9)

    if report.remark:
        document.add_heading("Remark", level=2)
        document.add_paragraph(report.remark)

    document.add_heading("Summary by group", level=2)
    add_docx_table(document, GROUP_HEADERS, [group_cells(group) for group in report.groups])

    if report.findings:
        document.add_heading("Key findings", level=2)
        document.add_paragraph(findings_caption(report))
        add_docx_table(
            document,
            FINDING_HEADERS,
            [finding_cells(finding, 600) for finding in report.findings],
        )

    document.add_heading("Test results", level=2)
    add_docx_table(
        document,
        RESULT_HEADERS,
        [result_cells(row, 600) for row in report.rows],
        status_index=STATUS_COLUMN,
    )

    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def write_xlsx_header(sheet, row: int, headers: list[str]) -> None:
    for column, title in enumerate(headers, 1):
        target = sheet.cell(row=row, column=column, value=title)
        target.font = Font(bold=True, color="FFFFFF")
        target.fill = PatternFill("solid", fgColor=HEADER_HEX)
        target.alignment = Alignment(vertical="center")


def build_xlsx(report: Report) -> bytes:
    workbook = Workbook()
    summary = workbook.active
    summary.title = "Summary"
    summary["A1"] = f"QA Test Report: {report.project_name}"
    summary["A1"].font = Font(bold=True, size=14)
    summary["A2"] = BRAND_LINE
    summary["A2"].font = Font(bold=True, size=10, color=BRAND_HEX)

    row = 3
    for label, value in summary_pairs(report):
        summary.cell(row=row, column=1, value=label).font = Font(bold=True)
        summary.cell(row=row, column=2, value=value).alignment = Alignment(horizontal="left")
        row += 1

    if report.remark:
        row += 1
        summary.cell(row=row, column=1, value="Remark").font = Font(bold=True)
        remark = summary.cell(row=row, column=2, value=report.remark)
        remark.alignment = Alignment(wrap_text=True, vertical="top")
        summary.merge_cells(start_row=row, start_column=2, end_row=row, end_column=6)
        summary.row_dimensions[row].height = max(30, 15 * (report.remark.count("\n") + 2))
        row += 1

    row += 1
    write_xlsx_header(summary, row, GROUP_HEADERS)
    for group in report.groups:
        row += 1
        for column, value in enumerate(group_cells(group), 1):
            summary.cell(row=row, column=column, value=value)

    for column, width in enumerate([22, 48, 10, 10, 10, 10], 1):
        summary.column_dimensions[get_column_letter(column)].width = width

    if report.findings:
        findings = workbook.create_sheet("Findings")
        write_xlsx_header(findings, 1, FINDING_HEADERS)
        for index, item in enumerate(report.findings, 2):
            for column, value in enumerate(finding_cells(item, 2000), 1):
                target = findings.cell(row=index, column=column, value=value)
                target.alignment = Alignment(wrap_text=True, vertical="top")
        for column, width in enumerate([10, 10, 40, 100], 1):
            findings.column_dimensions[get_column_letter(column)].width = width
        findings.freeze_panes = "A2"

    results = workbook.create_sheet("Results")
    write_xlsx_header(results, 1, RESULT_HEADERS)
    for index, item in enumerate(report.rows, 2):
        for column, value in enumerate(result_cells(item, 2000), 1):
            target = results.cell(row=index, column=column, value=value)
            target.alignment = Alignment(wrap_text=True, vertical="top")
            if column - 1 == STATUS_COLUMN:
                target.font = Font(bold=True, color=status_hex(value))

    for column, width in enumerate([12, 40, 40, 10, 12, 12, 10, 80], 1):
        results.column_dimensions[get_column_letter(column)].width = width
    results.freeze_panes = "A2"
    results.auto_filter.ref = f"A1:{get_column_letter(len(RESULT_HEADERS))}{max(len(report.rows) + 1, 1)}"

    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


FORMATS = {
    "pdf": ("pdf", "application/pdf", build_pdf),
    "docx": (
        "docx",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        build_docx,
    ),
    "xlsx": (
        "xlsx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        build_xlsx,
    ),
}


def render(report: Report, fmt: str) -> tuple[str, str, bytes]:
    extension, media_type, builder = FORMATS[fmt]
    return f"{report.filename}.{extension}", media_type, builder(report)