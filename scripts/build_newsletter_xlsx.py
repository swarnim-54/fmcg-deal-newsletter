"""Builds sample_output/newsletter.xlsx: a business-facing Excel version of the
newsletter (Headline Deals sheet, styled) plus the full scored deal table
(Full Deal Data sheet) for anyone who wants to filter/pivot."""
import json

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

ACCENT = "1F6F3D"
ACCENT_LIGHT = "E9F5EC"
GREY = "6B7280"
DARK = "1A202C"
FONT_NAME = "Arial"

with open("data/sample_newsletter_structure.json") as f:
    structure = json.load(f)
with open("data/sample_deals_scored.json") as f:
    scored = json.load(f)

wb = Workbook()

# ---------------------------------------------------------------------
# Sheet 1: Newsletter (headline deals, formatted for skimming)
# ---------------------------------------------------------------------
ws = wb.active
ws.title = "Newsletter"
ws.sheet_view.showGridLines = False
ws.column_dimensions["A"].width = 3
ws.column_dimensions["B"].width = 110

title_font = Font(name=FONT_NAME, size=20, bold=True, color=ACCENT)
subtitle_font = Font(name=FONT_NAME, size=11, italic=True, color=GREY)
section_font = Font(name=FONT_NAME, size=14, bold=True, color=ACCENT)
deal_title_font = Font(name=FONT_NAME, size=11, bold=True, color=DARK)
blurb_font = Font(name=FONT_NAME, size=10, color=DARK)
meta_font = Font(name=FONT_NAME, size=9, italic=True, color=GREY)

row = 1
ws.cell(row=row, column=2, value="FMCG Deal Intelligence — Weekly Newsletter").font = title_font
row += 1
ws.cell(row=row, column=2, value=f"Covering deal activity from the {structure['period_covered']}").font = subtitle_font
row += 2

ws.cell(row=row, column=2, value="HEADLINE DEALS").font = section_font
row += 1
for d in structure["headline_deals"]:
    title = d["title"] + (f"  ({d['deal_size']})" if d["deal_size"] else "")
    c = ws.cell(row=row, column=2, value=title)
    c.font = deal_title_font
    c.alignment = Alignment(wrap_text=True, vertical="top")
    row += 1
    c = ws.cell(row=row, column=2, value=d["blurb"])
    c.font = blurb_font
    c.alignment = Alignment(wrap_text=True, vertical="top")
    row += 1
    corrob = f"  |  also reported by {', '.join(d['also_reported_by'])}" if d["also_reported_by"] else ""
    meta = f"Source: {d['source']}{corrob}  |  Credibility: {d['credibility_label']}  |  {d['url']}"
    c = ws.cell(row=row, column=2, value=meta)
    c.font = meta_font
    c.alignment = Alignment(wrap_text=True, vertical="top")
    row += 2

for section in ["Acquisitions", "Investments & Funding", "Divestitures & Spin-offs", "Mergers & Joint Ventures", "Other Deal Activity"]:
    items = structure["other_activity"].get(section, [])
    if not items:
        continue
    ws.cell(row=row, column=2, value=section.upper()).font = section_font
    row += 1
    for it in items:
        title = "•  " + it["title"] + (f"  ({it['deal_size']})" if it["deal_size"] else "")
        c = ws.cell(row=row, column=2, value=title)
        c.font = deal_title_font
        c.alignment = Alignment(wrap_text=True, vertical="top")
        row += 1
        c = ws.cell(row=row, column=2, value=it["blurb"])
        c.font = blurb_font
        c.alignment = Alignment(wrap_text=True, vertical="top")
        row += 1
        meta = f"{it['source']}  |  Credibility: {it['credibility_label']}  |  {it['url']}"
        c = ws.cell(row=row, column=2, value=meta)
        c.font = meta_font
        c.alignment = Alignment(wrap_text=True, vertical="top")
        row += 2

ws.cell(row=row, column=2,
        value=f"Generated {structure['generated_at']}Z  |  "
              f"{structure['stats']['total_items_after_filtering']} deal-relevant items "
              f"after de-duplication & relevance filtering.").font = meta_font

# ---------------------------------------------------------------------
# Sheet 2: Full Deal Data (the raw scored table, for filtering/pivoting)
# ---------------------------------------------------------------------
ws2 = wb.create_sheet("Full Deal Data")
cols = ["title", "deal_type", "deal_size_detected", "relevance_score", "credibility_score",
        "credibility_label", "source_name", "also_reported_by", "corroboration_count",
        "is_press_release", "published", "matched_companies", "url"]
headers = ["Title", "Deal Type", "Deal Size", "Relevance Score", "Credibility Score",
           "Credibility", "Source", "Also Reported By", "Corroboration Count",
           "Is Press Release", "Published", "Matched Companies", "URL"]

header_fill = PatternFill(start_color=ACCENT, end_color=ACCENT, fill_type="solid")
header_font = Font(name=FONT_NAME, size=10, bold=True, color="FFFFFF")
cell_font = Font(name=FONT_NAME, size=10, color=DARK)
thin = Side(style="thin", color="D1D5DB")
border = Border(left=thin, right=thin, top=thin, bottom=thin)

for j, h in enumerate(headers, start=1):
    c = ws2.cell(row=1, column=j, value=h)
    c.font = header_font
    c.fill = header_fill
    c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    c.border = border

scored_sorted = sorted(scored, key=lambda x: x["relevance_score"], reverse=True)
for i, item in enumerate(scored_sorted, start=2):
    for j, col in enumerate(cols, start=1):
        val = item.get(col, "")
        if isinstance(val, list):
            val = ", ".join(val)
        c = ws2.cell(row=i, column=j, value=val)
        c.font = cell_font
        c.alignment = Alignment(vertical="top", wrap_text=(col in ("title", "matched_companies", "also_reported_by")))
        c.border = border
    if i % 2 == 0:
        for j in range(1, len(headers) + 1):
            ws2.cell(row=i, column=j).fill = PatternFill(start_color=ACCENT_LIGHT, end_color=ACCENT_LIGHT, fill_type="solid")

widths = [42, 16, 12, 12, 12, 24, 16, 20, 12, 12, 18, 24, 46]
for j, w in enumerate(widths, start=1):
    ws2.column_dimensions[get_column_letter(j)].width = w
ws2.freeze_panes = "A2"

wb.save("sample_output/newsletter.xlsx")
print("Wrote sample_output/newsletter.xlsx")
