# Builds dist\MotumRege.zip, what people download:  .venv\Scripts\pyinstaller --noconfirm MotumRege.spec
import importlib.metadata
import os
import shutil
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files
from PyInstaller.utils.win32.versioninfo import FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo

# What the Task Manager and the file's properties show. GitHub gives the tag as the version
version = os.environ.get("GITHUB_REF_NAME", "own build")
shown = {"FileDescription": "MotumRege", "ProductName": "MotumRege", "FileVersion": version, "ProductVersion": version}
about_exe = VSVersionInfo(ffi=FixedFileInfo(), kids=[
    StringFileInfo([StringTable("040904B0", [StringStruct(*pair) for pair in shown.items()])]), VarFileInfo([VarStruct("Translation", [1033, 1200])])])

parts = []
for script, name, console in (("motum.py", "MotumRege", False), ("task.py", "task", True)):
    found = Analysis([script], datas=[("MotumRege.ico", "."), *collect_data_files("faster_whisper")] if script == "motum.py" else [],
                     excludes=["av"])  # GPL codecs, see voice.py
    found.binaries = [b for b in found.binaries if "videoio_ffmpeg" not in b[0]]  # OpenCV's video files, not used
    parts += [EXE(PYZ(found.pure), found.scripts, exclude_binaries=True, name=name, console=console, icon="MotumRege.ico", version=about_exe, upx=False),
              found.binaries, found.datas]
COLLECT(*parts, name="MotumRege", upx=False)

out = Path(DISTPATH, "MotumRege")
for name in ("README.md", "LICENSE", "install-skill.bat"):
    shutil.copy(name, out)
(out / "version.txt").write_text(version)  # update.py compares it with the newest release
shutil.copytree("skill", out / "skill")
shutil.copytree("assets", out / "assets")
shutil.copytree("licenses", out / "licenses")
shutil.copy(Path(sys.base_prefix, "LICENSE.txt"), out / "licenses" / "Python.txt")
listed = []
for package in importlib.metadata.distributions():
    about = package.metadata
    if about["Name"] in ("av", "pip", "setuptools"):
        continue
    listed.append(f"{about['Name']} {package.version}: {about['License-Expression'] or about['License'] or ''}".splitlines()[0]
                  + f"  https://pypi.org/project/{about['Name']}/")
    for file in package.files or []:
        if any(word in file.name.lower() for word in ("licen", "copying", "notice")) and file.suffix not in (".py", ".pyc") and file.locate().is_file():
            to = out / "licenses" / about["Name"]
            to.mkdir(exist_ok=True)
            shutil.copy(file.locate(), to)
(out / "licenses" / "packages.txt").write_text("\n".join(sorted(listed, key=str.lower)) + "\n", encoding="utf-8")
shutil.make_archive(str(out), "zip", DISTPATH, "MotumRege")
