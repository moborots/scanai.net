
from __future__ import annotations

from typing import Any

import cv2
import numpy as np


MAX_PIXELS = 40_000_000
MAX_PROCESS_WIDTH = 1800
MAX_SKEW_SIZE = 1200
MAX_TABLE_SIZE = 1800


def decode_image(raw: bytes) -> np.ndarray:
    """Decode image bytes into a BGR OpenCV image."""

    if not raw:
        raise ValueError("فایل تصویر خالی است.")

    image = cv2.imdecode(
        np.frombuffer(raw, dtype=np.uint8),
        cv2.IMREAD_COLOR
    )

    if image is None:
        raise ValueError("فرمت تصویر معتبر یا قابل پشتیبانی نیست.")

    height, width = image.shape[:2]

    if width * height > MAX_PIXELS:
        raise ValueError("حداکثر اندازه مجاز تصویر ۴۰ مگاپیکسل است.")

    return image


def resize_for_processing(
    image: np.ndarray,
    max_width: int = MAX_PROCESS_WIDTH
) -> np.ndarray:
    """Resize large images while preserving aspect ratio."""

    height, width = image.shape[:2]

    if width <= max_width:
        return image

    scale = max_width / width

    new_width = max_width
    new_height = max(1, int(height * scale))

    return cv2.resize(
        image,
        (new_width, new_height),
        interpolation=cv2.INTER_AREA
    )


def correct_skew(gray: np.ndarray) -> tuple[np.ndarray, float]:
    """
    Estimate rotation on a smaller image and rotate the original image
    only once. This is faster for large documents.
    """

    if gray.ndim != 2:
        gray = cv2.cvtColor(gray, cv2.COLOR_BGR2GRAY)

    if float(np.std(gray)) < 3:
        return gray, 0.0

    height, width = gray.shape[:2]

    scale = min(
        1.0,
        MAX_SKEW_SIZE / max(width, height)
    )

    if scale < 1.0:
        small = cv2.resize(
            gray,
            None,
            fx=scale,
            fy=scale,
            interpolation=cv2.INTER_AREA
        )
    else:
        small = gray

    blurred = cv2.GaussianBlur(
        small,
        (3, 3),
        0
    )

    _, binary = cv2.threshold(
        blurred,
        0,
        255,
        cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU
    )

    points = cv2.findNonZero(binary)

    if points is None or len(points) < 20:
        return gray, 0.0

    angle = float(cv2.minAreaRect(points)[-1])

    if angle < -45:
        angle = 90 + angle
    elif angle > 45:
        angle -= 90

    if abs(angle) < 0.35 or abs(angle) > 12:
        return gray, 0.0

    center = (width / 2.0, height / 2.0)

    matrix = cv2.getRotationMatrix2D(
        center,
        angle,
        1.0
    )

    rotated = cv2.warpAffine(
        gray,
        matrix,
        (width, height),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_REPLICATE
    )

    return rotated, angle


def enhance_gray(gray: np.ndarray) -> np.ndarray:
    """
    Fast enhancement.
    Avoid expensive non-local means denoising on large images.
    """

    if gray.ndim != 2:
        gray = cv2.cvtColor(
            gray,
            cv2.COLOR_BGR2GRAY
        )

    clahe = cv2.createCLAHE(
        clipLimit=2.0,
        tileGridSize=(8, 8)
    )

    enhanced = clahe.apply(gray)

    blurred = cv2.GaussianBlur(
        enhanced,
        (0, 0),
        0.8
    )

    sharpened = cv2.addWeighted(
        enhanced,
        1.15,
        blurred,
        -0.15,
        0
    )

    return sharpened


def prepare_document_variants(
    image: np.ndarray
) -> list[tuple[str, np.ndarray]]:
    """
    Generate OCR-friendly image variants.
    """

    if image.ndim == 3:
        gray = cv2.cvtColor(
            image,
            cv2.COLOR_BGR2GRAY
        )
    else:
        gray = image.copy()

    height, width = gray.shape[:2]

    if width < 1000:
        scale = min(
            1.5,
            1000.0 / max(width, 1)
        )

        gray = cv2.resize(
            gray,
            None,
            fx=scale,
            fy=scale,
            interpolation=cv2.INTER_CUBIC
        )

    elif width > MAX_PROCESS_WIDTH:
        gray = cv2.resize(
            gray,
            None,
            fx=MAX_PROCESS_WIDTH / width,
            fy=MAX_PROCESS_WIDTH / width,
            interpolation=cv2.INTER_AREA
        )

    gray, _ = correct_skew(gray)

    enhanced = enhance_gray(gray)

    variants = [
        ("grayscale", gray),
        ("enhanced", enhanced)
    ]

    _, otsu = cv2.threshold(
        enhanced,
        0,
        255,
        cv2.THRESH_BINARY + cv2.THRESH_OTSU
    )

    variants.append(("otsu", otsu))

    adaptive = cv2.adaptiveThreshold(
        enhanced,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        35,
        11
    )

    variants.append(("adaptive", adaptive))

    return variants


def detect_table_regions(
    image: np.ndarray
) -> list[dict[str, int]]:
    """
    Detect visible-line tables.
    Detection is performed on a resized image,
    but returned coordinates refer to the original image.
    """

    if image.ndim == 3:
        gray = cv2.cvtColor(
            image,
            cv2.COLOR_BGR2GRAY
        )
    else:
        gray = image.copy()

    original_height, original_width = gray.shape[:2]

    if original_width < 2 or original_height < 2:
        return []

    scale = min(
        1.0,
        MAX_TABLE_SIZE / max(original_width, original_height)
    )

    if scale < 1.0:
        work = cv2.resize(
            gray,
            None,
            fx=scale,
            fy=scale,
            interpolation=cv2.INTER_AREA
        )
    else:
        work = gray

    height, width = work.shape[:2]

    binary = cv2.adaptiveThreshold(
        work,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV,
        31,
        10
    )

    horizontal_len = max(20, width // 30)
    vertical_len = max(20, height // 30)

    horizontal_kernel = cv2.getStructuringElement(
        cv2.MORPH_RECT,
        (horizontal_len, 1)
    )

    vertical_kernel = cv2.getStructuringElement(
        cv2.MORPH_RECT,
        (1, vertical_len)
    )

    horizontal = cv2.morphologyEx(
        binary,
        cv2.MORPH_OPEN,
        horizontal_kernel,
        iterations=1
    )

    vertical = cv2.morphologyEx(
        binary,
        cv2.MORPH_OPEN,
        vertical_kernel,
        iterations=1
    )

    grid = cv2.add(
        horizontal,
        vertical
    )

    grid = cv2.dilate(
        grid,
        cv2.getStructuringElement(
            cv2.MORPH_RECT,
            (3, 3)
        ),
        iterations=1
    )

    contours, _ = cv2.findContours(
        grid,
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE
    )

    regions: list[dict[str, int]] = []

    min_area = max(
        500,
        int(width * height * 0.002)
    )

    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)

        area = w * h

        if area < min_area:
            continue

        if w < width * 0.12:
            continue

        if h < height * 0.04:
            continue

        # Convert coordinates back to original image.
        original_x = int(x / scale)
        original_y = int(y / scale)
        original_w = int(w / scale)
        original_h = int(h / scale)

        regions.append({
            "x": original_x,
            "y": original_y,
            "width": original_w,
            "height": original_h
        })

    regions.sort(
        key=lambda item: (
            item["width"] * item["height"]
        ),
        reverse=True
    )

    return regions[:20]


def analyze_document_layout(
    image: np.ndarray
) -> dict[str, Any]:

    height, width = image.shape[:2]

    tables = detect_table_regions(image)

    return {
        "width": int(width),
        "height": int(height),
        "table_count": len(tables),
        "tables": tables,
        "table_detection_method": "resized visible-line heuristic",
        "table_detection_warning": (
            "جدول‌های بدون خطوط مرئی ممکن است شناسایی نشوند."
        )
    }


def preprocess_image(
    raw: bytes
) -> tuple[bytes, dict[str, Any]]:
    """
    Fast preprocessing API.
    Returns PNG bytes and image metadata.
    """

    image = decode_image(raw)

    original_height, original_width = image.shape[:2]

    # Reduce very large images before expensive operations.
    if original_width > MAX_PROCESS_WIDTH:
        scale = MAX_PROCESS_WIDTH / original_width

        image = cv2.resize(
            image,
            None,
            fx=scale,
            fy=scale,
            interpolation=cv2.INTER_AREA
        )

    gray = cv2.cvtColor(
        image,
        cv2.COLOR_BGR2GRAY
    )

    deskewed, angle = correct_skew(gray)

    enhanced = enhance_gray(deskewed)

    processed = cv2.adaptiveThreshold(
        enhanced,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        35,
        11
    )

    ok, encoded = cv2.imencode(
        ".png",
        processed,
        [
            cv2.IMWRITE_PNG_COMPRESSION,
            3
        ]
    )

    if not ok:
        raise RuntimeError(
            "ذخیره تصویر پردازش‌شده ناموفق بود."
        )

    metadata: dict[str, Any] = {
        "width": int(original_width),
        "height": int(original_height),
        "processed_width": int(processed.shape[1]),
        "processed_height": int(processed.shape[0]),
        "deskew_angle": round(float(angle), 2),
        "preprocessing": (
            "resize+grayscale+clahe+deskew+adaptive"
        )
    }

    return encoded.tobytes(), metadata
