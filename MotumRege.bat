@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\pythonw.exe (
  uv run --no-project --python 3.12 python -m venv --without-pip .venv && uv pip install -r requirements.txt || (pause & exit /b 1)
)
if not exist .venv\Scripts\MotumRege.exe (
  %SystemRoot%\Microsoft.NET\Framework64\v4.0.30319\csc /nologo /target:winexe /platform:x64 /win32icon:MotumRege.ico /out:.venv\Scripts\MotumRege.exe MotumRege.cs || (pause & exit /b 1)
)
start "" .venv\Scripts\MotumRege.exe
