$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$Python = if (Test-Path ".\.venv\Scripts\python.exe") { ".\.venv\Scripts\python.exe" } else { "python" }
$env:SEOULMATE_RELOAD = "0"
$env:SEOULMATE_DOCS = "1"
& $Python backend\app.py
