$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path ".venv")) {
    py -3.15 -m venv .venv
}
& ".\.venv\Scripts\python.exe" -m pip install -r "engine\requirements.txt"
& ".\.venv\Scripts\python.exe" -m uvicorn engine.app.main:app --host 127.0.0.1 --port 8765
