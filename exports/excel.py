"""Create a formatted Excel workbook from normalized job records."""
from io import BytesIO
from typing import Any

import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


def jobs_to_xlsx(jobs: list[dict[str, Any]]) -> bytes:
    columns = ["Title", "Company", "Location", "Work mode", "Employment type", "Experience", "Salary", "Skills", "Match score", "Application status", "Source", "Demo record", "Job URL", "Description"]
    rows = [[job.get("title", ""), job.get("company", ""), job.get("location", ""), job.get("work_mode", ""),
        job.get("employment_type", ""), job.get("experience", ""), job.get("salary", ""), ", ".join(job.get("skills", [])),
        job.get("match_score", ""), job.get("application_status", ""), job.get("source", ""),
        "Demo" if job.get("is_demo") else "No", job.get("url", ""), job.get("description", "")] for job in jobs]
    stream = BytesIO()
    pd.DataFrame(rows, columns=columns).to_excel(stream, index=False, sheet_name="Job list", engine="openpyxl")
    stream.seek(0)
    workbook = load_workbook(stream)
    sheet = workbook["Job list"]
    header_fill = PatternFill("solid", fgColor="176B4D")
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(vertical="center")
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    widths = [30, 28, 24, 16, 18, 16, 25, 36, 14, 20, 30, 14, 38, 75]
    for index, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=cell.column in (8, 14))
    stream = BytesIO()
    workbook.save(stream)
    return stream.getvalue()
