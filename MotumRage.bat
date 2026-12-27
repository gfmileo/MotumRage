@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\pythonw.exe (
  uv run --no-project --python 3.12 python -m venv --without-pip .venv && uv pip install -r requirements.txt || (pause & exit /b 1)
)
if not exist .venv\Scripts\MotumRage.exe (
  %SystemRoot%\Microsoft.NET\Framework64\v4.0.30319\csc /nologo /target:winexe /platform:x64 /win32icon:MotumRage.ico /out:.venv\Scripts\MotumRage.exe MotumRage.cs || (pause & exit /b 1)
)
start "" .venv\Scripts\MotumRage.exe
