import csv
import io
from dataclasses import dataclass

import fitz
import openpyxl
from docx import Document

@dataclass
class PdfPageItem:
    page_number: int
    text: str | None
    image_bytes: bytes | None = None
    needs_ocr: bool = False

def parse_txt_or_md(raw_bytes: bytes) -> str:
    return raw_bytes.decode("utf-8")

def parse_csv(raw_bytes: bytes) -> str:
    text = raw_bytes.decode("utf-8")
    reader = csv.reader(io.StringIO(text))
    return "\n".join("\t".join(row) for row in reader)

def parse_docx(raw_bytes: bytes) -> str:
    doc = Document(io.BytesIO(raw_bytes))
    parts: list[str] = []
    ns = "{http://openxmlformats.org}"
    for block in doc.element.body:
        if block.tag.endswith("p"):
            text = "".join(block.itertext()).strip()
            if text:
                parts.append(text)
        elif block.tag.endswith("tbl"):
            for row in block.findall(f".//{ns}tr"):
                cells = [
                    "".join(tc.itertext()).strip()
                    for tc in row.findall(f".//{ns}tc")
                ]
                if any(cells):
                    parts.append("\t".join(cells))
    return "\n".join(parts)

def parse_xlsx_visible_only(raw_bytes: bytes) -> str:
    wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), data_only=True)
    parts: list[str] = []
    for sheet in wb.worksheets:
        if sheet.sheet_state != "visible":
            continue
        hidden_cols = {
            col_letter
            for col_letter, dim in sheet.column_dimensions.items()
            if dim.hidden
        }
        for row_idx in range(1, sheet.max_row + 1):
            row_dim = sheet.row_dimensions.get(row_idx)
            if row_dim and row_dim.hidden:
                continue
            row_vals: list[str] = []
            for col_idx in range(1, sheet.max_column + 1):
                col_letter = openpyxl.utils.get_column_letter(col_idx)
                if col_letter in hidden_cols:
                    continue
                val = sheet.cell(row=row_idx, column=col_idx).value
                row_vals.append("" if val is None else str(val))
            if any(v.strip() for v in row_vals):
                parts.append("\t".join(row_vals).rstrip())
    return "\n".join(parts)

def inspect_pdf_pages(raw_bytes: bytes, min_text_chars: int = 20) -> list[PdfPageItem]:
    doc = fitz.open(stream=raw_bytes, filetype="pdf")
    items: list[PdfPageItem] = []
    for idx, page in enumerate(doc):
        page_num = idx + 1
        extracted = page.get_text("text").strip()
        if len(extracted) >= min_text_chars:
            items.append(PdfPageItem(page_number=page_num, text=extracted, needs_ocr=False))
        else:
            pix = page.get_pixmap(dpi=200)
            items.append(
                PdfPageItem(
                    page_number=page_num,
                    text=None,
                    image_bytes=pix.tobytes("png"),
                    needs_ocr=True,
                )
            )
    return items
