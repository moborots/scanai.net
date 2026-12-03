
from __future__ import annotations

import re
from typing import Any

import cv2
import numpy as np

from .recognition import (
    load_image,
    normalize_text,
    run_single_ocr,
)


# ==================================================
# CONFIGURATION
# ==================================================

MAX_TABLES = 5

MIN_TABLE_WIDTH = 100
MIN_TABLE_HEIGHT = 45

MIN_CELL_WIDTH = 10
MIN_CELL_HEIGHT = 8

CELL_PADDING = 8

MAX_TABLE_IMAGE_WIDTH = 1800
MAX_CELL_WIDTH = 500

# OCR: ابتدا یک بار؛ فقط در صورت نیاز یک بار دیگر
PRIMARY_OCR_CONFIG = "--oem 1 --psm 7"
FALLBACK_OCR_CONFIG = "--oem 1 --psm 6"

RETRY_CONFIDENCE = 55.0
REVIEW_CONFIDENCE = 60.0


# ==================================================
# TEXT NORMALIZATION
# ==================================================

def normalize_digits(text: str) -> str:
    persian = "۰۱۲۳۴۵۶۷۸۹"
    arabic = "٠١٢٣٤٥٦٧٨٩"

    for i, char in enumerate(persian):
        text = text.replace(char, str(i))

    for i, char in enumerate(arabic):
        text = text.replace(char, str(i))

    return text


def clean_cell_text(text: str) -> str:
    text = normalize_text(text or "")

    text = text.replace("\u200e", "")
    text = text.replace("\u200f", "")
    text = text.replace("\u202a", "")
    text = text.replace("\u202c", "")

    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n+", " ", text)

    return text.strip()


def is_numeric_text(text: str) -> bool:
    normalized = normalize_digits(text)

    cleaned = re.sub(
        r"[\s,./٬٫\-+()%]",
        "",
        normalized,
    )

    return bool(cleaned) and cleaned.isdigit()


# ==================================================
# IMAGE PREPROCESSING
# ==================================================

def prepare_table_image(
    image: np.ndarray,
) -> tuple[np.ndarray, float]:

    if image is None or image.size == 0:
        raise ValueError("تصویر ورودی خالی است.")

    if image.ndim == 3:
        gray = cv2.cvtColor(
            image,
            cv2.COLOR_BGR2GRAY,
        )
    elif image.ndim == 2:
        gray = image.copy()
    else:
        raise ValueError("فرمت تصویر معتبر نیست.")

    height, width = gray.shape

    # فقط تصاویر خیلی کوچک کمی بزرگ شوند.
    # از بزرگ‌نمایی شدید کل تصویر جلوگیری می‌کنیم.
    scale = 1.0

    if width < 1000:
        scale = min(1.3, 1000 / max(width, 1))

        gray = cv2.resize(
            gray,
            None,
            fx=scale,
            fy=scale,
            interpolation=cv2.INTER_CUBIC,
        )

    # محدود کردن عرض تصویر برای پردازش سریع‌تر
    elif width > MAX_TABLE_IMAGE_WIDTH:
        scale = MAX_TABLE_IMAGE_WIDTH / width

        gray = cv2.resize(
            gray,
            None,
            fx=scale,
            fy=scale,
            interpolation=cv2.INTER_AREA,
        )

    # حذف نویز سنگین عمداً انجام نمی‌شود.
    # خطوط و متن در تصاویر فاکتور تا حد امکان حفظ می‌شوند.

    binary = cv2.adaptiveThreshold(
        gray,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV,
        31,
        9,
    )

    return binary, scale


# ==================================================
# POSITION MERGING
# ==================================================

def merge_positions(
    positions: np.ndarray,
    gap: int = 5,
) -> list[int]:

    if positions.size == 0:
        return []

    positions = np.sort(
        positions.astype(int)
    )

    groups = [[int(positions[0])]]

    for value in positions[1:]:
        value = int(value)

        if value - groups[-1][-1] <= gap:
            groups[-1].append(value)
        else:
            groups.append([value])

    return [
        int(round(sum(group) / len(group)))
        for group in groups
    ]


def filter_close_lines(
    positions: list[int],
    minimum_gap: int = 10,
) -> list[int]:

    if not positions:
        return []

    result = [positions[0]]

    for position in positions[1:]:
        if position - result[-1] >= minimum_gap:
            result.append(position)
        else:
            result[-1] = int(
                (result[-1] + position) / 2
            )

    return result


# ==================================================
# TABLE LINE DETECTION
# ==================================================

def extract_grid(
    binary: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:

    height, width = binary.shape

    horizontal_kernel = cv2.getStructuringElement(
        cv2.MORPH_RECT,
        (max(20, width // 35), 1),
    )

    vertical_kernel = cv2.getStructuringElement(
        cv2.MORPH_RECT,
        (1, max(18, height // 30)),
    )

    horizontal = cv2.morphologyEx(
        binary,
        cv2.MORPH_OPEN,
        horizontal_kernel,
        iterations=1,
    )

    vertical = cv2.morphologyEx(
        binary,
        cv2.MORPH_OPEN,
        vertical_kernel,
        iterations=1,
    )

    return horizontal, vertical


def find_grid_lines(
    binary_crop: np.ndarray,
) -> tuple[list[int], list[int]]:

    height, width = binary_crop.shape

    horizontal, vertical = extract_grid(
        binary_crop
    )

    row_projection = np.count_nonzero(
        horizontal,
        axis=1,
    )

    col_projection = np.count_nonzero(
        vertical,
        axis=0,
    )

    row_threshold = max(
        15,
        int(width * 0.18),
    )

    col_threshold = max(
        12,
        int(height * 0.16),
    )

    rows = np.where(
        row_projection >= row_threshold
    )[0]

    cols = np.where(
        col_projection >= col_threshold
    )[0]

    horizontal_lines = merge_positions(
        rows,
        gap=6,
    )

    vertical_lines = merge_positions(
        cols,
        gap=6,
    )

    horizontal_lines = filter_close_lines(
        horizontal_lines,
        minimum_gap=8,
    )

    vertical_lines = filter_close_lines(
        vertical_lines,
        minimum_gap=8,
    )

    horizontal_lines = [
        p for p in horizontal_lines
        if 0 <= p < height
    ]

    vertical_lines = [
        p for p in vertical_lines
        if 0 <= p < width
    ]

    return horizontal_lines, vertical_lines


# ==================================================
# TABLE REGION DETECTION
# ==================================================

def find_table_regions(
    binary: np.ndarray,
) -> list[tuple[int, int, int, int]]:

    horizontal, vertical = extract_grid(
        binary
    )

    grid = cv2.add(
        horizontal,
        vertical,
    )

    kernel = cv2.getStructuringElement(
        cv2.MORPH_RECT,
        (3, 3),
    )

    grid = cv2.dilate(
        grid,
        kernel,
        iterations=1,
    )

    contours, _ = cv2.findContours(
        grid,
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE,
    )

    regions = []

    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)

        if w < MIN_TABLE_WIDTH:
            continue

        if h < MIN_TABLE_HEIGHT:
            continue

        if w / max(h, 1) < 1.1:
            continue

        regions.append(
            (x, y, w, h)
        )

    regions.sort(
        key=lambda item: item[2] * item[3],
        reverse=True,
    )

    selected = []

    for region in regions:
        x, y, w, h = region

        duplicate = False

        for sx, sy, sw, sh in selected:
            ix1 = max(x, sx)
            iy1 = max(y, sy)

            ix2 = min(x + w, sx + sw)
            iy2 = min(y + h, sy + sh)

            intersection = (
                max(0, ix2 - ix1)
                * max(0, iy2 - iy1)
            )

            smaller = min(
                w * h,
                sw * sh,
            )

            if intersection / max(smaller, 1) > 0.80:
                duplicate = True
                break

        if not duplicate:
            selected.append(region)

        if len(selected) >= MAX_TABLES:
            break

    return sorted(
        selected,
        key=lambda item: (item[1], item[0]),
    )


# ==================================================
# FAST CELL PREPROCESSING
# ==================================================

def prepare_cell(
    cell: np.ndarray,
) -> np.ndarray:

    if cell is None or cell.size == 0:
        return np.empty((0, 0), dtype=np.uint8)

    if cell.ndim == 3:
        gray = cv2.cvtColor(
            cell,
            cv2.COLOR_BGR2GRAY,
        )
    else:
        gray = cell.copy()

    # حاشیه خطوط جدول قبلاً از crop حذف شده است.
    # از inpainting سنگین برای تک‌تک سلول‌ها استفاده نمی‌کنیم.

    height, width = gray.shape

    # بزرگ‌نمایی کنترل‌شده
    if width < 220:
        scale = min(
            2.0,
            220 / max(width, 1),
        )

        gray = cv2.resize(
            gray,
            None,
            fx=scale,
            fy=scale,
            interpolation=cv2.INTER_CUBIC,
        )

    elif width > MAX_CELL_WIDTH:
        scale = MAX_CELL_WIDTH / width

        gray = cv2.resize(
            gray,
            None,
            fx=scale,
            fy=scale,
            interpolation=cv2.INTER_AREA,
        )

    # افزایش ملایم وضوح
    clahe = cv2.createCLAHE(
        clipLimit=1.8,
        tileGridSize=(4, 4),
    )

    enhanced = clahe.apply(gray)

    return cv2.copyMakeBorder(
        enhanced,
        CELL_PADDING,
        CELL_PADDING,
        CELL_PADDING,
        CELL_PADDING,
        cv2.BORDER_CONSTANT,
        value=255,
    )


# ==================================================
# OCR
# ==================================================

def score_ocr_result(
    text: str,
    confidence: float,
) -> float:

    if not text:
        return -100.0

    score = confidence

    if len(text.strip()) <= 1:
        score -= 15

    if not re.search(
        r"[\w\u0600-\u06FF]",
        text,
    ):
        score -= 20

    return score


def execute_cell_ocr(
    image: np.ndarray,
    config: str,
) -> dict[str, Any]:

    result = run_single_ocr(
        image,
        config,
    )

    text = clean_cell_text(
        result.get("text", "")
    )

    confidence = float(
        result.get("confidence", 0.0)
    )

    return {
        "text": text,
        "confidence": confidence,
        "score": score_ocr_result(
            text,
            confidence,
        ),
        "config": config,
    }


def recognize_cell(
    cell: np.ndarray,
) -> dict[str, Any]:

    if cell is None or cell.size == 0:
        return {
            "text": "",
            "confidence": 0.0,
            "review_required": True,
            "empty": True,
            "attempt_count": 0,
            "alternatives": [],
        }

    prepared = prepare_cell(cell)

    if prepared.size == 0:
        return {
            "text": "",
            "confidence": 0.0,
            "review_required": True,
            "empty": True,
            "attempt_count": 0,
            "alternatives": [],
        }

    attempts = []

    # تلاش اول: OCR معمولی
    try:
        first = execute_cell_ocr(
            prepared,
            PRIMARY_OCR_CONFIG,
        )

        attempts.append(first)

    except Exception:
        first = {
            "text": "",
            "confidence": 0.0,
            "score": -100.0,
            "config": PRIMARY_OCR_CONFIG,
        }

    best = first

    # فقط سلول‌های ضعیف دوباره OCR می‌شوند.
    if (
        not first["text"]
        or first["confidence"] < RETRY_CONFIDENCE
    ):
        try:
            second = execute_cell_ocr(
                prepared,
                FALLBACK_OCR_CONFIG,
            )

            attempts.append(second)

            if second["score"] > best["score"]:
                best = second

        except Exception:
            pass

    text = best["text"]
    confidence = best["confidence"]

    return {
        "text": text,
        "normalized_numeric_text": normalize_digits(text),
        "is_numeric": is_numeric_text(text),
        "confidence": round(confidence, 2),
        "selected_config": best["config"],
        "attempt_count": len(attempts),
        "alternatives": [
            {
                "text": item["text"],
                "confidence": round(
                    item["confidence"],
                    2,
                ),
                "config": item["config"],
            }
            for item in attempts
        ],
        "empty": not bool(text),
        "review_required": (
            not bool(text)
            or confidence < REVIEW_CONFIDENCE
        ),
    }


# ==================================================
# ROW CLASSIFICATION
# ==================================================

SUMMARY_KEYWORDS = [
    "جمع کل",
    "جمع مبلغ",
    "مبلغ نهایی",
    "مالیات",
    "عوارض",
    "تخفیف",
    "قابل پرداخت",
    "جمع",
    "مالیات و عوارض",
]


def classify_row(
    cells: list[dict[str, Any]],
) -> str:

    text = " ".join(
        cell.get("text", "")
        for cell in cells
    )

    normalized = text.replace(
        " ",
        "",
    )

    for keyword in SUMMARY_KEYWORDS:
        if keyword.replace(" ", "") in normalized:
            return "summary"

    if any(
        keyword in text
        for keyword in (
            "شرح کالا",
            "شرح خدمات",
            "کد کالا",
        )
    ):
        return "header"

    if not text.strip():
        return "empty"

    return "item"


# ==================================================
# SINGLE TABLE RECOGNITION
# ==================================================

def recognize_one_table(
    gray: np.ndarray,
    binary: np.ndarray,
    region: tuple[int, int, int, int],
    scale: float,
    table_index: int,
) -> dict[str, Any]:

    x, y, w, h = region

    crop = binary[
        y:y + h,
        x:x + w,
    ]

    horizontal_lines, vertical_lines = find_grid_lines(
        crop
    )

    if len(horizontal_lines) < 2:
        return {
            "table_index": table_index,
            "rows": [],
            "error": "خطوط افقی جدول کافی نیست.",
        }

    if len(vertical_lines) < 2:
        return {
            "table_index": table_index,
            "rows": [],
            "error": "خطوط عمودی جدول کافی نیست.",
        }

    rows = []

    for row_index in range(
        len(horizontal_lines) - 1
    ):
        y1 = horizontal_lines[row_index]
        y2 = horizontal_lines[row_index + 1]

        if y2 - y1 < MIN_CELL_HEIGHT:
            continue

        cells = []

        for col_index in range(
            len(vertical_lines) - 1
        ):
            x1 = vertical_lines[col_index]
            x2 = vertical_lines[col_index + 1]

            if x2 - x1 < MIN_CELL_WIDTH:
                continue

            inner_x1 = x1 + 3
            inner_x2 = x2 - 3

            inner_y1 = y1 + 3
            inner_y2 = y2 - 3

            if inner_x2 <= inner_x1:
                continue

            if inner_y2 <= inner_y1:
                continue

            # تبدیل مختصات تصویر کوچک‌شده به تصویر اصلی
            ox1 = max(
                0,
                int((x + inner_x1) / scale),
            )

            ox2 = min(
                gray.shape[1],
                int((x + inner_x2) / scale),
            )

            oy1 = max(
                0,
                int((y + inner_y1) / scale),
            )

            oy2 = min(
                gray.shape[0],
                int((y + inner_y2) / scale),
            )

            if ox2 <= ox1 or oy2 <= oy1:
                continue

            original_cell = gray[
                oy1:oy2,
                ox1:ox2,
            ]

            result = recognize_cell(
                original_cell
            )

            cells.append({
                "column_index_left_to_right": col_index + 1,
                "column_index_right_to_left": (
                    len(vertical_lines) - 1 - col_index
                ),
                "bbox": {
                    "x": ox1,
                    "y": oy1,
                    "width": ox2 - ox1,
                    "height": oy2 - oy1,
                },
                **result,
            })

        if cells:
            rows.append({
                "row_index": len(rows) + 1,
                "row_type": classify_row(cells),
                "cells": cells,
            })

    return {
        "table_index": table_index,
        "bbox": {
            "x": int(x / scale),
            "y": int(y / scale),
            "width": int(w / scale),
            "height": int(h / scale),
        },
        "row_count": len(rows),
        "column_count": max(
            (
                len(row["cells"])
                for row in rows
            ),
            default=0,
        ),
        "rows": rows,
    }


# ==================================================
# PUBLIC API
# ==================================================

def recognize_table_image(
    image: np.ndarray,
) -> dict[str, Any]:

    if image is None or image.size == 0:
        raise ValueError("تصویر معتبر نیست.")

    if image.ndim == 3:
        gray = cv2.cvtColor(
            image,
            cv2.COLOR_BGR2GRAY,
        )
    elif image.ndim == 2:
        gray = image.copy()
    else:
        raise ValueError("ابعاد تصویر نامعتبر است.")

    binary, scale = prepare_table_image(
        gray
    )

    regions = find_table_regions(
        binary
    )

    tables = []

    for index, region in enumerate(
        regions,
        start=1,
    ):
        table = recognize_one_table(
            gray=gray,
            binary=binary,
            region=region,
            scale=scale,
            table_index=index,
        )

        tables.append(table)

    total_cells = 0
    review_cells = 0
    total_confidence = 0.0
    confidence_count = 0

    for table in tables:
        for row in table.get("rows", []):
            for cell in row.get("cells", []):
                total_cells += 1

                if cell.get("review_required"):
                    review_cells += 1

                confidence = cell.get(
                    "confidence",
                    0.0,
                )

                if cell.get("text"):
                    total_confidence += confidence
                    confidence_count += 1

    average_confidence = (
        total_confidence / confidence_count
        if confidence_count
        else 0.0
    )

    return {
        "detected": bool(tables),
        "table_count": len(tables),
        "tables": tables,
        "summary": {
            "cell_count": total_cells,
            "cells_needing_review": review_cells,
            "average_confidence": round(
                average_confidence,
                2,
            ),
            "method": "OpenCV + Tesseract (Optimized)",
        },
        "limitations": [
            "تشخیص جدول‌های دارای خطوط انجام می‌شود.",
            "ستون‌ها بر اساس موقعیت مکانی مرتب می‌شوند.",
            "سلول‌های ادغام‌شده ممکن است نیازمند اصلاح باشند.",
            "تشخیص معنایی کامل عنوان ستون‌ها انجام نمی‌شود.",
            "مبالغ استخراج‌شده باید با تصویر اصلی بررسی شوند.",
        ],
    }


def recognize_tables(
    raw: bytes,
) -> dict[str, Any]:

    if not raw:
        raise ValueError("فایل تصویر خالی است.")

    image = load_image(raw)

    return recognize_table_image(
        image
    )
