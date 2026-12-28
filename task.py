"""Hands a task to the open bar, opens one only if none is, and prints how it goes:  .venv\\Scripts\\python task.py "what to do"

Ends with 0 when the task is done. Stopping this program stops the task. The skill in skill\\motumrege runs it."""

import contextlib
import signal
import subprocess
import sys
import time
from pathlib import Path

PIPE = r"\\.\pipe\MotumRege"
BAR = Path(sys.executable).with_name("MotumRege.exe")  # beside task.exe, or beside python.exe in .venv
MEANS = {"say": "It says", "asking": "It waits for the owner's answer in the bar", "paused": "Paused", "idle": "Done"}


def connect():
    with contextlib.suppress(FileNotFoundError):
        return open(PIPE, "r+b", buffering=0)
    listed = subprocess.run(["tasklist", "/fi", f"imagename eq {BAR.name}"], capture_output=True).stdout
    is_open = BAR.name.encode() in listed
    if not is_open:
        subprocess.Popen(["explorer", str(BAR)])  # started by the desktop, it outlives the shell this runs in
    for _ in range(20 if is_open else 80):  # it may still be starting
        time.sleep(0.25)
        with contextlib.suppress(FileNotFoundError):
            return open(PIPE, "r+b", buffering=0)
    sys.exit("The open bar is from before an update. The owner has to quit it and open it again." if is_open
             else "The bar did not open. Start MotumRege yourself and see what it says.")


def main() -> None:
    signal.signal(signal.SIGINT, signal.SIG_DFL)  # Ctrl+C works while it waits for the bar
    sys.stdout.reconfigure(encoding="utf-8")
    task = " ".join(" ".join(sys.argv[1:]).split())
    if not task:
        sys.exit("Say what to do.")
    with connect() as bar, contextlib.suppress(OSError):  # Windows calls it an error when the bar closes
        bar.write(task.encode() + b"\n")
        for line in bar:
            kind, _, text = line.decode().strip().partition(": ")
            if kind == "busy":
                sys.exit(text)
            if text == "Stopped.":
                sys.exit("The owner stopped it.")
            print(f"{MEANS[kind]}: {text}", flush=True)
            if kind == "idle":
                return
            if text.startswith("Stopped: "):  # an error that trying again does not help
                sys.exit(1)
    sys.exit("The bar was closed.")


if __name__ == "__main__":
    main()
