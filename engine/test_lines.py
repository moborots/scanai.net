
import cv2
import numpy as np
import pytesseract
from pathlib import Path

pytesseract.pytesseract.tesseract_cmd = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)

image = cv2.imread("test-art-big.png")

if image is None:
    raise FileNotFoundError("test-art-big.png پیدا نشد")

gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

# جداسازی نوشته از پس‌زمینه سفید
_, binary = cv2.threshold(
    gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU
)

# پیدا کردن محدوده خطوط با بررسی پیکسل‌های هر ردیف
projection = np.sum(binary > 0, axis=1)
active_rows = np.where(projection > 2)[0]

if len(active_rows) == 0:
    raise RuntimeError("هیچ نوشته‌ای در تصویر پیدا نشد.")

# گروه‌بندی ردیف‌های نزدیک به هم
groups = []
start = previous = int(active_rows[0])

for row in active_rows[1:]:
    row = int(row)
    if row - previous > 12:
        groups.append((start, previous))
        start = row
    previous = row

groups.append((start, previous))

output = []

for index, (top, bottom) in enumerate(groups, 1):
    margin = 15
    top = max(0, top - margin)
    bottom = min(gray.shape[0], bottom + margin)

    line = gray[top:bottom, :]

    # حاشیه سفید برای کمک به تشخیص
    line = cv2.copyMakeBorder(
        line, 30, 30, 30, 30,
        cv2.BORDER_CONSTANT, value=255
    )

    cv2.imwrite(f"line-{index}.png", line)

    text = pytesseract.image_to_string(
        line,
        lang="fas",
        config="--oem 1 --psm 7",
        timeout=30
    )

    output.append(text.strip())

    print(f"\nخط {index}:")
    print(text.strip() or "[تشخیصی انجام نشد]")

print("\n===== نتیجه نهایی =====")
print("\n".join(output))
