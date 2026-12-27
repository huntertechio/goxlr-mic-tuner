$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path .venv)) { py -3.12 -m venv .venv }
.\.venv\Scripts\python.exe -m pip install -q -r requirements.txt
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --onefile --windowed --name GoXLRMicTuner --specpath build --icon "$PSScriptRoot\assets\icon.ico" --add-data "$PSScriptRoot\assets\icon.ico;assets" --add-data "$PSScriptRoot\assets\*.png;assets" src\app.py
