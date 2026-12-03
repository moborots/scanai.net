
from __future__ import annotations

import json
from io import BytesIO
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

from .database import (
    initialize,
    add_document,
    list_documents,
    get_document as db_get_document,
    delete_document as db_delete_document,
    update_document,
    count_documents,
)

from .imaging import preprocess_image
from .recognition import recognize_document
from .table_recognition import recognize_tables


# ==================================================
# Application
# ==================================================

app = FastAPI(
    title="MoboScanAI Engine",
    version="0.5.0",
    description="Persian and English Document OCR and Table Recognition",
)

MAX_FILE_SIZE = 20 * 1024 * 1024

ALLOWED_TYPES = {
    "image/png",
    "image/jpeg",
    "image/tiff",
    "image/bmp",
}

EXCEL_MEDIA_TYPE = (
    "application/vnd.openxmlformats-officedocument."
    "spreadsheetml.sheet"
)


@app.on_event("startup")
def startup():
    initialize()


# ==================================================
# Models
# ==================================================

class DocumentInput(BaseModel):
    file_name: str = Field(min_length=1, max_length=260)
    document_type: str = "نامشخص"
    extracted_text: str = ""
    fields: dict[str, Any] = Field(default_factory=dict)
    ocr: dict[str, Any] = Field(default_factory=dict)
    signature: dict[str, Any] = Field(default_factory=dict)
    review_status: str = "نیازمند بازبینی"


class CombinedExportInput(BaseModel):
    file_name: str = "MoboScanAI"
    document: dict[str, Any] = Field(default_factory=dict)
    table: dict[str, Any] = Field(default_factory=dict)
    headers: list[Any] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)


class TableExportInput(BaseModel):
    file_name: str = "MoboScanAI-Table"
    headers: list[Any] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)


# ==================================================
# File validation
# ==================================================

def validate_file(file: UploadFile, raw: bytes):
    if file.content_type not in ALLOWED_TYPES:
        raise HTTPException(
            status_code=415,
            detail="فرمت تصویر پشتیبانی نمی‌شود.",
        )

    if not raw:
        raise HTTPException(
            status_code=400,
            detail="فایل خالی است.",
        )

    if len(raw) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail="حداکثر حجم فایل ۲۰ مگابایت است.",
        )


# ==================================================
# Excel helpers
# ==================================================

def style_excel_sheet(ws):
    if ws.max_row >= 1:
        for cell in ws[1]:
            cell.font = Font(
                bold=True,
                color="FFFFFF",
            )

            cell.fill = PatternFill(
                fill_type="solid",
                fgColor="17365D",
            )

            cell.alignment = Alignment(
                horizontal="center",
                vertical="center",
                wrap_text=True,
            )

    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(
                horizontal="right",
                vertical="center",
                wrap_text=True,
            )

    ws.freeze_panes = "A2"

    if ws.max_row > 0 and ws.max_column > 0:
        ws.auto_filter.ref = ws.dimensions

    ws.sheet_view.rightToLeft = True


def create_excel_response(
    wb: Workbook,
    filename: str,
):
    stream = BytesIO()
    wb.save(stream)
    stream.seek(0)

    return StreamingResponse(
        stream,
        media_type=EXCEL_MEDIA_TYPE,
        headers={
            "Content-Disposition":
                f'attachment; filename="{filename}"'
        },
    )


def safe_filename(value: Any) -> str:
    name = str(value or "MoboScanAI")

    name = name.replace("\\", "_")
    name = name.replace("/", "_")
    name = name.replace('"', "_")
    name = name.replace("\r", "_")
    name = name.replace("\n", "_")

    return name.strip() or "MoboScanAI"


def add_key_value_sheet(
    wb: Workbook,
    title: str,
    data: dict[str, Any],
):
    ws = wb.create_sheet(title)

    ws.append(["عنوان", "مقدار"])

    for key, value in data.items():
        if isinstance(value, (dict, list)):
            value = json.dumps(
                value,
                ensure_ascii=False,
                default=str,
            )

        ws.append([
            str(key),
            "" if value is None else str(value),
        ])

    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 85

    style_excel_sheet(ws)

    return ws


def add_table_sheet(
    wb: Workbook,
    headers: list[Any],
    rows: list[list[Any]],
    title: str = "جدول اقلام",
):
    if not isinstance(headers, list):
        raise HTTPException(
            status_code=400,
            detail="ساختار ستون‌های جدول نامعتبر است.",
        )

    if not headers:
        raise HTTPException(
            status_code=400,
            detail="ستون‌های جدول ارسال نشده‌اند.",
        )

    if len(headers) > 100:
        raise HTTPException(
            status_code=400,
            detail="تعداد ستون‌های جدول بیش از حد مجاز است.",
        )

    if not isinstance(rows, list) or len(rows) > 10000:
        raise HTTPException(
            status_code=400,
            detail="تعداد یا ساختار ردیف‌های جدول نامعتبر است.",
        )

    ws = wb.create_sheet(title)

    ws.append([
        "" if header is None else str(header)
        for header in headers
    ])

    for row in rows:
        if not isinstance(row, list):
            raise HTTPException(
                status_code=400,
                detail="ساختار یکی از ردیف‌ها نامعتبر است.",
            )

        if len(row) != len(headers):
            raise HTTPException(
                status_code=400,
                detail="تعداد سلول‌های یک ردیف با تعداد ستون‌ها برابر نیست.",
            )

        ws.append([
            "" if value is None else str(value)
            for value in row
        ])

    for index in range(1, len(headers) + 1):
        ws.column_dimensions[
            get_column_letter(index)
        ].width = 24

    style_excel_sheet(ws)

    return ws


# ==================================================
# Health
# ==================================================

@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "MoboScanAI",
        "version": "0.5.0",
        "documents_count": count_documents(),
        "features": [
            "document_ocr",
            "table_recognition",
            "combined_recognition",
            "excel_export",
        ],
    }


# ==================================================
# Image preprocessing
# ==================================================

@app.post("/api/preprocess")
async def preprocess(file: UploadFile = File(...)):
    raw = await file.read()
    validate_file(file, raw)

    try:
        png, metadata = preprocess_image(raw)

        return StreamingResponse(
            BytesIO(png),
            media_type="image/png",
            headers={
                "X-Image-Width": str(metadata["width"]),
                "X-Image-Height": str(metadata["height"]),
            },
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"خطا در پیش‌پردازش تصویر: {exc}",
        ) from exc


# ==================================================
# Document recognition
# ==================================================

@app.post("/api/recognize")
async def recognize(file: UploadFile = File(...)):
    raw = await file.read()
    validate_file(file, raw)

    try:
        result = recognize_document(raw)

        result["file_name"] = file.filename or "unknown"

        return result

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"خطا در تشخیص متن سند: {exc}",
        ) from exc


# ==================================================
# Table recognition
# ==================================================

@app.post("/api/tables")
async def recognize_table_endpoint(
    file: UploadFile = File(...),
):
    raw = await file.read()
    validate_file(file, raw)

    try:
        result = recognize_tables(raw)

        result["file_name"] = file.filename or "unknown"

        return result

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"خطا در تشخیص جدول: {exc}",
        ) from exc


# ==================================================
# Combined recognition: Text + Tables
# ==================================================

@app.post("/api/recognize-all")
async def recognize_all(file: UploadFile = File(...)):
    raw = await file.read()
    validate_file(file, raw)

    file_name = file.filename or "unknown"

    response = {
        "file_name": file_name,
        "document": None,
        "table": None,
        "errors": [],
    }

    # Document OCR
    try:
        document_result = recognize_document(raw)

        response["document"] = document_result

    except Exception as exc:
        response["errors"].append({
            "module": "document",
            "message": str(exc),
        })

    # Table OCR
    try:
        table_result = recognize_tables(raw)

        response["table"] = table_result

    except Exception as exc:
        response["errors"].append({
            "module": "table",
            "message": str(exc),
        })

    # Both modules failed
    if (
        response["document"] is None
        and response["table"] is None
    ):
        raise HTTPException(
            status_code=500,
            detail={
                "message": "استخراج متن و جدول با خطا مواجه شد.",
                "errors": response["errors"],
            },
        )

    return response


# ==================================================
# Recognize and save document
# ==================================================

@app.post("/api/recognize-and-save")
async def recognize_and_save(file: UploadFile = File(...)):
    raw = await file.read()
    validate_file(file, raw)

    try:
        result = recognize_document(raw)

        payload = {
            "file_name": file.filename or "unknown",
            "document_type": result.get(
                "document_type",
                "نامشخص",
            ),
            "extracted_text": result.get(
                "extracted_text",
                "",
            ),
            "fields": result.get("fields", {}),
            "ocr": result.get("ocr", {}),
            "signature": result.get("signature", {}),
            "review_status": result.get(
                "review_status",
                "نیازمند بازبینی",
            ),
        }

        document_id = add_document(payload)

        return {
            "status": "recognized_and_saved",
            "id": document_id,
            "result": result,
        }

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"خطا هنگام تشخیص یا ذخیره سند: {exc}",
        ) from exc


# ==================================================
# Create document
# ==================================================

@app.post("/api/documents")
def create_document(item: DocumentInput):
    new_id = add_document(item.model_dump())

    return {
        "id": new_id,
        "status": "saved",
    }


# ==================================================
# List documents
# ==================================================

@app.get("/api/documents")
def documents():
    return list_documents()


# ==================================================
# Get document
# ==================================================

@app.get("/api/documents/{document_id}")
def get_document(document_id: int):
    record = db_get_document(document_id)

    if record is None:
        raise HTTPException(
            status_code=404,
            detail="سند پیدا نشد.",
        )

    return record


# ==================================================
# Update document
# ==================================================

@app.put("/api/documents/{document_id}")
def edit_document(
    document_id: int,
    changes: dict[str, Any],
):
    allowed_fields = {
        "file_name",
        "document_type",
        "extracted_text",
        "fields",
        "ocr",
        "signature",
        "review_status",
    }

    if not changes:
        raise HTTPException(
            status_code=400,
            detail="اطلاعاتی برای ویرایش ارسال نشده است.",
        )

    if not set(changes).issubset(allowed_fields):
        raise HTTPException(
            status_code=400,
            detail="فیلد نامعتبر ارسال شده است.",
        )

    updated = update_document(document_id, changes)

    if not updated:
        raise HTTPException(
            status_code=404,
            detail="سند پیدا نشد.",
        )

    return {
        "status": "updated",
        "id": document_id,
    }


# ==================================================
# Delete document
# ==================================================

@app.delete("/api/documents/{document_id}")
def remove_document(document_id: int):
    deleted = db_delete_document(document_id)

    if not deleted:
        raise HTTPException(
            status_code=404,
            detail="سند پیدا نشد.",
        )

    return {
        "status": "deleted",
        "id": document_id,
    }


# ==================================================
# Export database documents to Excel
# ==================================================

@app.get("/api/export")
def export_excel():
    records = list_documents()

    wb = Workbook()
    ws = wb.active
    ws.title = "MoboScanAI"

    headers = [
        "شناسه",
        "نام فایل",
        "نوع سند",
        "متن استخراج شده",
        "وضعیت امضا",
        "اطلاعات تکمیلی",
        "اطلاعات OCR",
        "اطلاعات امضا",
        "وضعیت بررسی",
        "تاریخ ثبت",
    ]

    ws.append(headers)

    for record in records:
        fields = record.get("fields") or {}
        ocr = record.get("ocr") or {}
        signature = record.get("signature") or {}

        ws.append([
            record.get("id"),
            record.get("file_name", ""),
            record.get("document_type", ""),
            record.get("extracted_text", ""),
            fields.get("signature_status", "نامشخص"),
            json.dumps(fields, ensure_ascii=False, default=str),
            json.dumps(ocr, ensure_ascii=False, default=str),
            json.dumps(signature, ensure_ascii=False, default=str),
            record.get("review_status", ""),
            record.get("created_at", ""),
        ])

    widths = [
        10, 30, 20, 65, 20,
        40, 35, 35, 25, 25,
    ]

    for index, width in enumerate(widths, start=1):
        ws.column_dimensions[
            get_column_letter(index)
        ].width = width

    style_excel_sheet(ws)

    return create_excel_response(
        wb,
        "MoboScanAI-Export.xlsx",
    )


# ==================================================
# Export edited table from WPF to Excel
# ==================================================

@app.post("/api/export-table")
def export_table_to_excel(data: TableExportInput):
    if not data.headers:
        raise HTTPException(
            status_code=400,
            detail="ستون‌های جدول ارسال نشده‌اند.",
        )

    wb = Workbook()

    add_table_sheet(
        wb,
        data.headers,
        data.rows,
        "Invoice Table",
    )

    return create_excel_response(
        wb,
        "MoboScanAI-Table.xlsx",
    )


# ==================================================
# Export combined document + table to Excel
# ==================================================

@app.post("/api/export-combined")
def export_combined_to_excel(data: CombinedExportInput):
    wb = Workbook()

    # Sheet 1: Document information
    document = data.document or {}

    document_info = {
        "نام فایل": data.file_name,
        "نوع سند": document.get(
            "document_type",
            "نامشخص",
        ),
        "متن کامل استخراج‌شده": document.get(
            "extracted_text",
            "",
        ),
        "اطلاعات تکمیلی": document.get(
            "fields",
            {},
        ),
        "اطلاعات OCR": document.get(
            "ocr",
            {},
        ),
        "اطلاعات امضا": document.get(
            "signature",
            {},
        ),
        "وضعیت بررسی": document.get(
            "review_status",
            "نیازمند بازبینی",
        ),
    }

    ws_text = wb.active
    ws_text.title = "متن و اطلاعات"

    ws_text.append(["عنوان", "مقدار"])

    for key, value in document_info.items():
        if isinstance(value, (dict, list)):
            value = json.dumps(
                value,
                ensure_ascii=False,
                default=str,
            )

        ws_text.append([
            key,
            "" if value is None else str(value),
        ])

    ws_text.column_dimensions["A"].width = 30
    ws_text.column_dimensions["B"].width = 85

    style_excel_sheet(ws_text)

    # Sheet 2: Table
    if data.headers:
        add_table_sheet(
            wb,
            data.headers,
            data.rows,
            "جدول اقلام",
        )

    else:
        ws_table = wb.create_sheet("جدول اقلام")

        ws_table.append([
            "اطلاعات خام تشخیص جدول",
        ])

        ws_table.append([
            json.dumps(
                data.table,
                ensure_ascii=False,
                indent=2,
                default=str,
            ),
        ])

        ws_table.column_dimensions["A"].width = 100

        style_excel_sheet(ws_table)

    return create_excel_response(
        wb,
        "MoboScanAI-Complete.xlsx",
    )
