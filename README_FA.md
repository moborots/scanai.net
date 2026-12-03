# MoboScanAI — نسخه پایه ترکیبی C# + Python

این بسته یک پروژه دسکتاپ ویندوزی با رابط C# WPF و سرویس محلی Python است.

## وضعیت واقعی این نسخه
- انتخاب تصویر و نمایش پیش‌نمایش در WPF: پیاده‌سازی شده
- ارتباط محلی WPF با Python: پیاده‌سازی شده
- پیش‌پردازش تصویر با OpenCV: پیاده‌سازی شده
- ذخیره سوابق پردازش در SQLite: پیاده‌سازی شده
- خروجی XLSX: پیاده‌سازی شده
- OCR: نقطه اتصال آماده است؛ تا نصب و تنظیم موتور OCR، صادقانه وضعیت «پیکربندی نشده» می‌دهد.
- تشخیص دست‌خط فارسی، استخراج فیلدهای چک و مقایسه امضا: در این نسخه هنوز مدل آموزش‌دیده و معتبر ندارند و به‌عنوان قابلیت تکمیل‌نشده علامت‌گذاری شده‌اند.

> تشخیص امضا با تصویر، احراز هویت یا اثبات اصالت امضا نیست. برای کاربرد بانکی واقعی به داده مجاز، ارزیابی تخصصی و تأیید انسانی نیاز است.

## پیش‌نیاز
- Python 3.15.2 x64
- .NET 10 SDK
- Windows 10/11 x64
- .NET 10 SDK
- Python 3.15.2 x64 (نسخه مورد استفاده پروژه).
- Python Version: 3.15.2 (64-bit)

Requirements:
- Python 3.15.2
- Tesseract OCR
- Persian Language Data (fas.traineddata)




py -3.15 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r engine\requirements.txt
.\.venv\Scripts\python.exe -m pip freeze > engine\requirements-full.txt   
- اینترنت فقط برای نصب اولیه بسته‌ها؛ پس از نصب می‌توان سرویس را محلی اجرا کرد.

## اجرای موتور Python
از پوشه اصلی پروژه در PowerShell:

```powershell
py -3.15 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r engine\requirements.txt
python -m uvicorn engine.app.main:app --host 127.0.0.1 --port 8765
```

## اجرای رابط C#
در ترمینال دوم
winget install Microsoft.DotNet.SDK.10 --exact --source winget 
Invoke-WebRequest https://dot.net/v1/dotnet-install.ps1 -OutFile dotnet-install.ps1
.\dotnet-install.ps1 -Channel 10.0

:

```powershell
dotnet run --project desktop\MoboScanAI.Wpf\MoboScanAI.Wpf.csproj
```




دالنود تشخیص 
برای نصب Tesseract OCR همراه با زبان فارسی و انگلیسی روی ویندوز، می‌توانی از PowerShell استفاده کنی.
۱. نصب Tesseract OCR
PowerShell را با دسترسی Administrator باز کن و اجرا کن:
winget install UB-Mannheim.TesseractOCR --exact --source winget


این نسخه ویندوزی Tesseract را نصب می‌کند. 
GitHub+1

۲. دانلود مدل زبان فارسی و انگلیسی
دستورات زیر را اجرا کن:
$TessData = "C:\Program Files\Tesseract-OCR\tessdata"

Invoke-WebRequest `
  "https://github.com/tesseract-ocr/tessdata_fast/raw/main/fas.traineddata" `
  -OutFile "$TessData\fas.traineddata"

Invoke-WebRequest `
  "https://github.com/tesseract-ocr/tessdata_fast/raw/main/eng.traineddata" `
  -OutFile "$TessData\eng.traineddata"


مدل fas برای فارسی و eng برای انگلیسی است.
۳. تنظیم PATH
$TesseractPath = "C:\Program Files\Tesseract-OCR"

$CurrentPath = [Environment]::GetEnvironmentVariable("Path", "Machine")

if ($CurrentPath -notlike "*$TesseractPath*") {
    [Environment]::SetEnvironmentVariable(
        "Path",
        "$CurrentPath;$TesseractPath",
        "Machine"
    )
}


۴. تست نصب
PowerShell را ببند و دوباره باز کن:
tesseract --version


زبان‌های نصب‌شده:
tesseract --list-langs


باید حداقل این دو زبان را ببینی:
eng
fas


۵. تست تشخیص فارسی
tesseract test.jpg stdout -l fas+eng


ترکیب پیشنهادی MoboScanAI
نرم‌افزار	نسخه
Python	3.15.2 64-bit
.NET SDK	10
Tesseract OCR	5.x
زبان OCR	fas + eng
OpenCV	از requirements
FastAPI	از requirements

دانلود رسمی و راهنمای نصب: Tesseract Windows.

نکته: اگر پوشه Tesseract در مسیر دیگری نصب شده، دستورات مرحله ۲ و ۳ را متناسب با مسیر نصب تغییر بده.

## گردش کار
1. موتور Python را اجرا کنید.
2. برنامه WPF را اجرا کنید.
3. «انتخاب تصویر» را بزنید.
4. «پیش‌پردازش» را اجرا کنید.
5. نتیجه در پوشه Pictures با نام `MoboScanAI-processed.png` ذخیره می‌شود.
6. برای آزمایش خروجی Excel، در این نسخه داده‌های نمونه را می‌توان از API با `POST /api/export` فرستاد.

## API محلی
- `GET /health`
- `POST /api/preprocess` — multipart با فیلد `file`، خروجی PNG
- `POST /api/documents` — ثبت نتیجه/رکورد بررسی‌شده
- `GET /api/documents` — فهرست رکوردها
- `POST /api/export` — ساخت فایل Excel از رکوردها

سرویس فقط روی `127.0.0.1` گوش می‌دهد و تصویر را به اینترنت ارسال نمی‌کند.
