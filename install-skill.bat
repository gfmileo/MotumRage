@echo off
rem Copies the skill into the folders of Claude Code, Codex and Antigravity, and writes the place of this folder into it.
cd /d "%~dp0"
powershell -NoProfile -Command "$ErrorActionPreference = 'Stop'; $q = [char]34; $here = (Get-Location).Path.Replace('\', '/'); $run = if (Test-Path task.exe) { $q + $here + '/task.exe' + $q } else { $q + $here + '/.venv/Scripts/python.exe' + $q + ' ' + $q + $here + '/task.py' + $q }; $text = [IO.File]::ReadAllText($here + '/skill/motumrege/SKILL.md').Replace('{run}', $run); foreach ($name in '.claude', '.agents') { $to = Join-Path $env:USERPROFILE ($name + '/skills/motumrege'); [void](New-Item -ItemType Directory -Force $to); [IO.File]::WriteAllText($to + '/SKILL.md', $text); 'Installed in ' + $to }"
pause
