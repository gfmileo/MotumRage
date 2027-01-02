"""A newer release on GitHub: is there one, get it, and put it in this app's place. Only the packaged app does this."""

import os
import re
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path

import brains

RELEASES = "https://github.com/gfmileo/MotumRege/releases"
NEW = Path(tempfile.gettempdir(), "MotumRege", "update")  # where the download waits for the app to close
# Runs beside the app: waits until it has closed, puts the new files over the old ones, opens the app again and tidies up.
# When the files can't be written, the old app opens and offers the update again.
# shortcut: a file that a new version no longer has stays in the folder, delete what the package does not list if one ever gets in the way
SWAP = ("Wait-Process -Id $env:MOTUM_PID -ErrorAction SilentlyContinue; "
        "robocopy $env:MOTUM_NEW $env:MOTUM_HERE /E /IS /IT /R:30 /W:1 | Out-Null; "  # IS, IT: also files that look the same
        "Start-Process (Join-Path $env:MOTUM_HERE 'MotumRege.exe'); "
        "Remove-Item (Split-Path $env:MOTUM_NEW) -Recurse -Force")


def number(tag: str):
    """(1, 3, 0) for v1.3.0. None for anything else, such as the "own build" of a package that is no release."""
    found = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", tag)
    return found and tuple(map(int, found.groups()))


def mine() -> str:
    """The version this package was built as. '' when the app runs from its source, which git keeps up to date."""
    try:
        return (brains.HERE / "version.txt").read_text().strip()
    except OSError:
        return ""


def newer() -> str:
    """The tag of a release newer than this app. '' when there is none, GitHub can't be reached, or this is no release."""
    have = number(mine())
    if not have:
        return ""
    try:
        with urllib.request.urlopen(urllib.request.Request(RELEASES + "/latest", method="HEAD"), timeout=10) as reply:
            tag = reply.url.rsplit("/", 1)[-1]  # GitHub sends on to .../releases/tag/v1.3.0
    except OSError:
        return ""
    return tag if (number(tag) or have) > have else ""


def fetch(tag: str) -> None:
    """Downloads that release and unpacks it into NEW."""
    # shortcut: it trusts GitHub and HTTPS, as the first download did. Check a signature here once the releases are signed.
    shutil.rmtree(NEW, ignore_errors=True)
    NEW.mkdir(parents=True)
    packed = NEW / "MotumRege.zip"
    with urllib.request.urlopen(f"{RELEASES}/download/{tag}/MotumRege.zip", timeout=60) as reply, open(packed, "wb") as file:
        shutil.copyfileobj(reply, file)
    with zipfile.ZipFile(packed) as zipped:  # a download that broke off is no zip file, and stops here
        zipped.extractall(NEW)
    packed.unlink()
    if not (NEW / "MotumRege" / "MotumRege.exe").is_file():
        raise RuntimeError("the download is not the app")


def swap() -> None:
    """Starts what puts the fetched version in this app's place once this app has closed. Close the app after this."""
    subprocess.Popen(["powershell", "-NoProfile", "-Command", SWAP], creationflags=brains.NO_WINDOW,
                     env={**os.environ, "MOTUM_PID": str(os.getpid()), "MOTUM_NEW": str(NEW / "MotumRege"), "MOTUM_HERE": str(brains.HERE)})
