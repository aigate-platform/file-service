import io
from uuid import uuid4
import httpx
import openpyxl
import pytest

from file_service.meta_storage import build_and_validate_meta
from file_service.ocr_client import OCRClient, OCRServiceError
from file_service.parsers import parse_csv, parse_txt_or_md, parse_xlsx_visible_only

def test_m05_parsers_and_xlsx_visible_only():
    assert parse_txt_or_md("Привет, мир!".encode("utf-8")) == "Привет, мир!"
    assert parse_csv(b"a,b\n1,2") == "a\tb\n1\t2"

    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = "VisibleCell"
    ws["B1"] = "HiddenColCell"
    ws["A2"] = "HiddenRowCell"
    ws.column_dimensions["B"].hidden = True
    ws.row_dimensions[2].hidden = True

    ws_hidden = wb.create_sheet("SecretSheet")
    ws_hidden.sheet_state = "hidden"
    ws_hidden["A1"] = "SecretSheetCell"

    buf = io.BytesIO()
    wb.save(buf)
    result = parse_xlsx_visible_only(buf.getvalue())
    assert "VisibleCell" in result
    assert "HiddenColCell" not in result
    assert "HiddenRowCell" not in result
    assert "SecretSheetCell" not in result

def test_m07_unicode_cyrillic_and_emoji_meta_offsets():
    text = "Документ 🚀 с кириллицей и эмодзи 👨‍👩‍👧‍👦."
    offsets = [{"page": 1, "start": 0, "end": len(text)}]
    meta = build_and_validate_meta(uuid4(), uuid4(), text, offsets)
    assert meta["char_count"] == len(text)
    assert text[meta["pages"][0]["start"] : meta["pages"][0]["end"]] == text

@pytest.mark.asyncio
async def test_m06_ocr_client_success_and_page_failure():
    def handler(request: httpx.Request) -> httpx.Response:
        if b"fail" in request.content:
            return httpx.Response(503, json={"detail": "OCR down"})
        return httpx.Response(200, json={"text": "Recognized text"})

    client = OCRClient(
        base_url="http://ocr-service",
        token="tok-ocr",
        transport=httpx.MockTransport(handler),
    )
    ok_text = await client.recognize(b"ok-png", "page1.png", trace_id="tr-1")
    assert ok_text == "Recognized text"

    with pytest.raises(OCRServiceError):
        await client.recognize(b"fail-png", "page2.png", trace_id="tr-2")
