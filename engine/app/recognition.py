from __future__ import annotations

import json
import os
import re
import urllib.request
from io import BytesIO
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytesseract
from PIL import Image, ImageOps

from .imaging import (
    analyze_document_layout,
    prepare_document_variants,
)

# ---------------------------------------------------------
# Tesseract configuration
# ---------------------------------------------------------

TESSERACT_PATH = Path(os.getenv(
    "TESSERACT_PATH",
    r"C:\Program Files\Tesseract-OCR\tesseract.exe"
))
TESSDATA_DIR = Path(os.getenv(
    "TESSDATA_DIR",
    r"C:\Program Files\Tesseract-OCR\tessdata"
))
OCR_LANGUAGES = os.getenv("OCR_LANGUAGES", "fas+eng")
MAX_IMAGE_SIZE = 20 * 1024 * 1024

# Different page layouts. PSM 6 is usually suitable for a block of text;
# PSM 11 is useful for sparse text; PSM 4 can help multi-column pages.
OCR_CONFIGS = [
    "--oem 1 --psm 6",
    "--oem 1 --psm 4",
    "--oem 1 --psm 11",
    "--oem 1 --psm 3",
]

if TESSERACT_PATH.exists():
    pytesseract.pytesseract.tesseract_cmd = str(TESSERACT_PATH)
if TESSDATA_DIR.exists():
    os.environ["TESSDATA_PREFIX"] = str(TESSDATA_DIR)


def check_ocr_engine() -> dict[str, Any]:
    result: dict[str, Any] = {
        "available": False,
        "version": None,
        "languages": [],
        "persian": False,
        "english": False,
        "error": None,
    }
    try:
        if not TESSERACT_PATH.exists():
            raise FileNotFoundError(f"Tesseract not found: {TESSERACT_PATH}")
        version = pytesseract.get_tesseract_version()
        languages = pytesseract.get_languages(config="")
        result.update({
            "available": True,
            "version": str(version),
            "languages": languages,
            "persian": "fas" in languages,
            "english": "eng" in languages,
        })
    except Exception as exc:
        result["error"] = str(exc)
    return result


def load_image(raw: bytes) -> np.ndarray:
    if not raw:
        raise ValueError("تصویر خالی است.")
    if len(raw) > MAX_IMAGE_SIZE:
        raise ValueError("حجم تصویر بیشتر از 20 مگابایت است.")
    try:
        pil_image = Image.open(BytesIO(raw))
        pil_image = ImageOps.exif_transpose(pil_image).convert("RGB")
        image = np.asarray(pil_image)
        return cv2.cvtColor(image, cv2.COLOR_RGB2BGR)
    except Exception as exc:
        raise ValueError(f"فایل تصویر معتبر نیست: {exc}") from exc


def normalize_text(text: str) -> str:
    if not text:
        return ""

    replacements = {
        "ي": "ی", "ى": "ی", "ك": "ک",
        "٠": "۰", "١": "۱", "٢": "۲", "٣": "۳",
        "٤": "۴", "٥": "۵", "٦": "۶", "٧": "۷",
        "٨": "۸", "٩": "۹",
    }
    for old, new in replacements.items():
        text = text.replace(old, new)

    # Move a leading full stop to the end of a Persian RTL line.
    text = re.sub(r"(?m)^\s*[.]\s*(\S.*)$", r"\1.", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def calculate_confidence(data: dict[str, Any]) -> float:
    values: list[float] = []
    for value, level in zip(data.get("conf", []), data.get("level", [])):
        try:
            confidence = float(value)
            if confidence >= 0 and int(level) == 5:
                values.append(confidence)
        except (ValueError, TypeError):
            continue
    if not values:
        return 0.0
    return round(sum(values) / len(values), 2)


def _candidate_score(confidence: float, text: str, word_count: int) -> float:
    """
    Rank OCR attempts. Confidence remains dominant, with a small tie-break
    preference for non-empty, more complete output. This is not a measure
    of semantic correctness.
    """
    if not text.strip() or word_count == 0:
        return 0.0
    useful_chars = len(re.sub(r"\s+", "", text))
    return confidence + min(word_count, 40) * 0.15 + min(useful_chars, 500) * 0.005


def run_single_ocr(image: np.ndarray, config: str) -> dict[str, Any]:
    pil_image = Image.fromarray(image)
    text = pytesseract.image_to_string(
        pil_image, lang=OCR_LANGUAGES, config=config, timeout=45
    )
    data = pytesseract.image_to_data(
        pil_image,
        lang=OCR_LANGUAGES,
        config=config,
        output_type=pytesseract.Output.DICT,
        timeout=45,
    )
    text = normalize_text(text)
    confidence = calculate_confidence(data)
    words = [word for word in text.split() if len(word.strip()) > 1]
    return {
        "text": text,
        "confidence": confidence,
        "word_count": len(words),
        "char_count": len(text),
        "config": config,
        "score": _candidate_score(confidence, text, len(words)),
    }


def local_ocr(image: np.ndarray) -> dict[str, Any]:
    engine = check_ocr_engine()
    if not engine["available"]:
        raise RuntimeError(engine["error"] or "Tesseract در دسترس نیست.")
    if not engine["persian"]:
        raise RuntimeError("زبان فارسی fas نصب نشده است.")

    variants = prepare_document_variants(image)
    candidates: list[dict[str, Any]] = []

    for variant_name, variant_image in variants:
        for config in OCR_CONFIGS:
            try:
                result = run_single_ocr(variant_image, config)
                result["variant"] = variant_name
                candidates.append(result)
            except Exception as exc:
                candidates.append({
                    "text": "",
                    "confidence": 0.0,
                    "word_count": 0,
                    "char_count": 0,
                    "config": config,
                    "score": 0.0,
                    "variant": variant_name,
                    "error": str(exc),
                })

    valid = [item for item in candidates if item.get("text", "").strip()]
    if not valid:
        raise RuntimeError(
            "متنی توسط OCR شناسایی نشد. تصویر را واضح‌تر، صاف‌تر و با وضوح بالاتر ارسال کنید."
        )

    best = max(
        valid,
        key=lambda item: (item["score"], item["confidence"], item["word_count"])
    )

    return {
        "text": best["text"],
        "language": OCR_LANGUAGES,
        "engine": "Tesseract",
        "mode": "local",
        "confidence": best["confidence"],
        "selected_config": best["config"],
        "selected_preprocessing": best["variant"],
        "word_count": best["word_count"],
        "char_count": best["char_count"],
        "attempt_count": len(candidates),
        "alternatives": [
            {
                "config": item["config"],
                "variant": item["variant"],
                "confidence": item["confidence"],
                "word_count": item["word_count"],
                "char_count": item["char_count"],
            }
            for item in sorted(
                valid, key=lambda item: item["score"], reverse=True
            )[:8]
        ],
    }


def cloud_ocr(raw: bytes) -> dict[str, Any]:
    endpoint = os.getenv("OCR_CLOUD_URL", "").strip()
    api_key = os.getenv("OCR_CLOUD_API_KEY", "").strip()
    if not endpoint:
        raise RuntimeError("آدرس سرویس OCR ابری تنظیم نشده است.")

    boundary = "----MoboScanAIFormBoundary"
    body = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="file"; filename="document.png"\r\n'
        "Content-Type: application/octet-stream\r\n\r\n"
    ).encode("utf-8") + raw + f"\r\n--{boundary}--\r\n".encode("utf-8")

    headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    request = urllib.request.Request(
        endpoint, data=body, headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            result = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        raise RuntimeError(f"خطا در اتصال به سرویس ابری: {exc}") from exc

    text = result.get("text", "")
    if not isinstance(text, str):
        raise RuntimeError("پاسخ سرویس ابری باید دارای فیلد text باشد.")

    return {
        "text": normalize_text(text),
        "language": result.get("language", "unknown"),
        "engine": result.get("engine", "Cloud OCR"),
        "mode": "cloud",
        "confidence": float(result.get("confidence", 0) or 0),
    }


def _ascii_digits(text: str) -> str:
    return text.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))


def extract_fields(text: str) -> dict[str, Any]:
    text = normalize_text(text)
    ascii_text = _ascii_digits(text)
    fields: dict[str, Any] = {}

    patterns = {
        "national_id": r"(?<!\d)(?:\d[\s\-]*){10}(?!\d)",
        "phone": r"(?<!\d)(?:(?:\+98|0098|0)?9\d{9})(?!\d)",
        "date": (
            r"(?<!\d)(?:13|14)\d{2}"
            r"[\/\-\.](?:0?[1-9]|1[0-2])"
            r"[\/\-\.](?:0?[1-9]|[12]\d|3[01])(?!\d)"
        ),
        "amount": (
            r"(?:مبلغ|جمع کل|قیمت|قابل پرداخت)"
            r"\s*[:：]?\s*([\d,٬]+)"
        ),
        "invoice_number": (
            r"(?:شماره فاکتور|شماره صورتحساب|فاکتور شماره)"
            r"\s*[:：]?\s*([\d]+)"
        ),
    }

    for field_name, pattern in patterns.items():
        matches = re.findall(pattern, ascii_text, flags=re.IGNORECASE)
        if matches:
            fields[field_name] = matches[0]

    # Postal code and national ID share a 10-digit shape. Do not assign
    # the same unlabelled number to both fields.
    return fields


def detect_document_type(text: str) -> str:
    normalized = normalize_text(text)
    rules = {
        "فاکتور": ["فاکتور", "صورتحساب", "جمع کل", "مالیات", "قابل پرداخت"],
        "چک": ["چک", "بانک", "در وجه", "مبلغ"],
        "نامه": ["موضوع:", "با سلام", "احتراما", "پیوست"],
        "رسید": ["رسید", "پرداخت شد", "شماره پیگیری", "تراکنش"],
        "فرم": ["نام و نام خانوادگی", "تاریخ تولد", "کد ملی", "امضا"],
    }
    scores = {
        doc_type: sum(1 for keyword in keywords if keyword in normalized)
        for doc_type, keywords in rules.items()
    }
    best_type = max(scores, key=scores.get)
    return best_type if scores[best_type] else "نامشخص"


def detect_signature(image: np.ndarray) -> dict[str, Any]:
    result: dict[str, Any] = {
        "detected": False,
        "count": 0,
        "regions": [],
        "verified": False,
        "method": "contour heuristic",
        "warning": (
            "این قابلیت فقط ناحیه‌های احتمالی امضا را پیدا می‌کند و "
            "اصالت یا هویت امضاکننده را تأیید نمی‌کند."
        ),
    }
    try:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image.copy()
        height, width = gray.shape[:2]
        lower = gray[int(height * 0.45):, :]
        edges = cv2.Canny(cv2.GaussianBlur(lower, (3, 3), 0), 40, 130)
        contours, _ = cv2.findContours(
            edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )

        regions = []
        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)
            area = w * h
            ratio = w / max(h, 1)
            if area < 150 or w < 20 or h < 5 or not 1.2 <= ratio <= 15:
                continue
            regions.append({
                "x": int(x), "y": int(y + int(height * 0.45)),
                "width": int(w), "height": int(h), "area": int(area),
            })

        regions.sort(key=lambda item: item["area"], reverse=True)
        result["regions"] = regions[:10]
        result["count"] = len(result["regions"])
        result["detected"] = bool(result["regions"])
    except Exception as exc:
        result["error"] = str(exc)
    return result


def recognize_document(raw: bytes) -> dict[str, Any]:
    image = load_image(raw)
    ocr_result = local_ocr(image)
    extracted_text = normalize_text(ocr_result.get("text", ""))

    fields = extract_fields(extracted_text)
    document_type = detect_document_type(extracted_text)
    signature = detect_signature(image)
    layout = analyze_document_layout(image)

    confidence = float(ocr_result.get("confidence", 0))
    if confidence >= 70:
        recognition_status = "موفق"
    elif confidence >= 30:
        recognition_status = "نیازمند بررسی"
    else:
        recognition_status = "ناموفق یا کم‌اطمینان"

    return {
        "document_type": document_type,
        "extracted_text": extracted_text,
        "fields": fields,
        "ocr": ocr_result,
        "signature": signature,
        "layout": layout,
        "recognition_status": recognition_status,
    }
