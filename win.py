"""Windows side: screen capture (eyes), input (hands) and the hook that notices the real user."""

import collections
import contextlib
import ctypes
import json
import os
import queue
import subprocess
import threading
import time
from ctypes import wintypes as w
from dataclasses import dataclass

import cv2
import dxcam
import numpy as np

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # real pixels on every monitor

PTR = ctypes.c_size_t
TAG = 0x4D52  # marks our own input, so the hook can tell it from the user's
FPS = 20
LONG_EDGE = 1280  # size of the picture the model sees
PICTURES = (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif", ".tif", ".tiff")


# -- eyes ----------------------------------------------------------------------------------------
def jpeg(img: np.ndarray) -> bytes:
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()


def picture(path: str, edge: int = LONG_EDGE) -> np.ndarray | None:
    """A picture file, at most `edge` wide and high. None for any other file, and for one that can't be read."""
    if not path.lower().endswith(PICTURES):
        return None  # nothing else is opened: it could be a film of many gigabytes
    try:
        img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)  # imread can't open a path with an accent in it
    except (OSError, cv2.error):
        return None
    if img is None:
        return None
    k = min(1, edge / max(img.shape[:2]))
    return cv2.resize(img, (max(1, round(img.shape[1] * k)), max(1, round(img.shape[0] * k))), interpolation=cv2.INTER_AREA)


@dataclass
class Frame:
    img: np.ndarray
    t: float
    screen: int
    rect: tuple  # left, top, width, height on the desktop
    grid: int = 0  # 1000 when the model counts from 0 to 1000 across the picture, 0 when it counts pixels

    @property
    def size(self) -> tuple:
        """What x and y go up to."""
        return (self.grid, self.grid) if self.grid else (self.img.shape[1], self.img.shape[0])

    def jpeg(self) -> bytes:
        return jpeg(self.img)

    def to_desktop(self, x: float, y: float) -> tuple:
        """The model's x and y -> 0..1 -> desktop pixel."""
        left, top, width, height = self.rect
        return left + x / self.size[0] * width, top + y / self.size[1] * height


class Eyes(threading.Thread):
    """Grabs one monitor from the GPU at FPS and keeps only the newest frames, so nobody ever reads a stale queue."""

    def __init__(self):
        super().__init__(daemon=True)
        self.ring = collections.deque(maxlen=3)
        self.screen = 1
        self.count = len(dxcam.output_info().strip().splitlines())
        self.changed_at = time.monotonic()
        self.error = ""

    def use(self, screen: int) -> None:
        if screen != self.screen:
            self.screen = screen
            self.ring.clear()

    def outputs(self) -> list:
        return (getattr(dxcam, "__factory").outputs or [[]])[0]  # none while they are listed again, or with every monitor off

    def screen_of(self, hwnd) -> int:
        """The number of the monitor a window is on."""
        monitor = user32.MonitorFromWindow(w.HWND(hwnd), 2)
        return next((n for n, out in enumerate(self.outputs(), 1) if out.hmonitor == monitor), self.screen)

    def recount(self) -> None:
        """Lists the monitors again. dxcam does it once, but one that is switched off or unplugged renumbers the others."""
        watched = [out.devicename for out in self.outputs()][self.screen - 1:self.screen]
        getattr(dxcam, "__factory").__init__()
        names = [out.devicename for out in self.outputs()]
        self.count = len(dxcam.output_info().strip().splitlines())
        if not watched or names[self.screen - 1:self.screen] != watched:  # its number now belongs to another monitor, or to none
            self.screen = names.index(watched[0]) + 1 if watched and watched[0] in names else 1
            self.ring.clear()

    def latest(self) -> Frame:
        for _ in range(100):
            if self.ring and self.ring[-1].screen == self.screen:
                return self.ring[-1]
            time.sleep(0.05)
        raise RuntimeError(f"no picture of screen {self.screen}: {self.error or 'is it asleep or locked?'}")

    def run(self) -> None:
        cams, thumb, of, plugged, failed = {}, None, None, user32.GetSystemMetrics(80), 0
        while True:
            start, n = time.monotonic(), self.screen
            try:
                if plugged != (now := user32.GetSystemMetrics(80)):  # how many monitors Windows shows the desktop on
                    plugged, failed = now, 0
                    raise RuntimeError("a monitor was switched on or off")
                if n not in cams:
                    cams[n] = dxcam.create(output_idx=n - 1, output_color="BGR")
                raw = cams[n].grab(new_frame_only=False)  # an unchanged screen gives the last picture again
                if raw is not None:
                    at = cams[n]._output.desc.DesktopCoordinates
                    height, width = raw.shape[:2]
                    k = min(1, LONG_EDGE / max(width, height))
                    img = cv2.resize(raw, (round(width * k), round(height * k)), interpolation=cv2.INTER_AREA)
                    new = cv2.cvtColor(cv2.resize(img, (96, 54), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
                    # 30: new digits in Calculator move a thumbnail pixel by 57, a clock tick by 15, a blinking text cursor by 8
                    if of != n or new.shape != thumb.shape or cv2.absdiff(new, thumb).max() > 30:
                        thumb, of, self.changed_at = new, n, start
                    self.ring.append(Frame(img, start, n, (at.left, at.top, width, height)))
                self.error, failed = "", 0
            except Exception as exc:  # resolution change, sleep, a full-screen game, a monitor on or off: start the cameras again
                self.error = str(exc)
                for cam in [cams.pop(number) for number in list(cams)]:
                    with contextlib.suppress(Exception):  # an error here would end this thread and leave the app blind
                        cam.release()
                with contextlib.suppress(Exception):
                    if failed % 20 == 0:  # at once, then every 10 s: listing makes a new graphics device each time
                        self.recount()
                failed += 1
                time.sleep(0.5)
            time.sleep(max(0.001, 1 / FPS - (time.monotonic() - start)))

    def settle(self, since: float, react: float = 0.25, quiet: float = 0.12, limit: float = 1.2) -> None:
        """Wait until the screen has reacted to what was done at `since` and is still again."""
        while (now := time.monotonic()) - since < limit:
            if now - max(self.changed_at, since) > quiet and (self.changed_at > since or now - since > react):
                return
            time.sleep(0.01)


def covered(seen: np.ndarray, now: np.ndarray, x: float, y: float) -> bool:
    """True when the spot looks different from the picture the model decided on: the click would hit something else."""
    if seen.shape != now.shape:
        return True
    box = np.s_[max(0, int(y) - 10):int(y) + 10, max(0, int(x) - 16):int(x) + 16]
    return float(cv2.absdiff(seen[box], now[box]).mean()) > 25


# -- windows and apps ----------------------------------------------------------------------------
user32.GetForegroundWindow.restype = user32.GetShellWindow.restype = w.HWND
user32.LoadImageW.restype = w.HANDLE
user32.MonitorFromWindow.restype = w.HANDLE
ENUM = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
TERMINALS = {"ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS", "mintty", "PuTTY"}


def title(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(200)
    user32.GetWindowTextW(w.HWND(hwnd), buf, 200)
    return buf.value


def is_ours(hwnd) -> bool:
    pid = w.DWORD()
    user32.GetWindowThreadProcessId(w.HWND(hwnd), ctypes.byref(pid))
    return pid.value == os.getpid()


def windows() -> list:
    """(handle, title) of the windows a person would see on the taskbar, front first."""
    found = []

    def visit(hwnd, _):
        cloaked = w.DWORD()
        dwmapi.DwmGetWindowAttribute(w.HWND(hwnd), 14, ctypes.byref(cloaked), 4)
        tool = user32.GetWindowLongW(w.HWND(hwnd), -20) & 0x80
        if user32.IsWindowVisible(w.HWND(hwnd)) and not cloaked.value and not tool and title(hwnd) and not is_ours(hwnd):
            found.append((hwnd, title(hwnd)))
        return True

    user32.EnumWindows(ENUM(visit), 0)
    return [x for x in found if x[1] != "Program Manager"]


def runs_commands(hwnd) -> bool:
    """A terminal or the Run box: whatever is typed there is executed."""
    name = ctypes.create_unicode_buffer(100)
    user32.GetClassNameW(w.HWND(hwnd), name, 100)
    return name.value in TERMINALS or (name.value == "#32770" and title(hwnd) == "Run")


def bring_forward(hwnd) -> None:
    if user32.IsIconic(w.HWND(hwnd)):
        user32.ShowWindow(w.HWND(hwnd), 9)
    # Windows lets a program take the front only right after input of its own: an unused key does that
    send(key(0xE8), key(0xE8, up=True))
    user32.SetForegroundWindow(w.HWND(hwnd))
    time.sleep(0.05)
    if user32.GetForegroundWindow() != hwnd:
        raise OSError(f"Windows did not bring {title(hwnd)!r} to the front: click it")


class Apps(dict):
    """Installed apps, name -> id, read once in the background."""

    def __init__(self):
        super().__init__()
        threading.Thread(target=self._load, daemon=True).start()

    def _load(self) -> None:
        out = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command",
             "[Console]::OutputEncoding=[Text.Encoding]::UTF8; ConvertTo-Json -Compress @(Get-StartApps)"],
            capture_output=True, timeout=60, creationflags=0x08000000).stdout
        for app in json.loads(out or b"[]"):
            self.setdefault(app["Name"].lower(), app["AppID"])

    def open(self, name: str) -> None:
        """A web address, an open window or an installed app. Never a path or a command: the name comes from a model."""
        low = name.lower().strip()
        if low.startswith(("https://", "http://")):
            return os.startfile(name.strip())
        for hwnd, text in windows():
            if low in text.lower():
                return bring_forward(hwnd)
        app = self.get(low) or next((self[n] for n in sorted(self, key=len) if low in n), None)
        if not app:
            raise ValueError(f"no window or installed app is called {name!r}")
        os.startfile(f"shell:AppsFolder\\{app}")


# -- hands ---------------------------------------------------------------------------------------
class MOUSE(ctypes.Structure):
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("data", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", PTR)]


class KEY(ctypes.Structure):
    _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", PTR)]


class _U(ctypes.Union):
    _fields_ = [("mi", MOUSE), ("ki", KEY)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", w.DWORD), ("u", _U)]


user32.SendInput.argtypes = [w.UINT, ctypes.POINTER(INPUT), ctypes.c_int]

VK = {c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}
VK |= {f"f{n}": 0x6F + n for n in range(1, 13)}
VK |= {
    "ctrl": 0xA2, "control": 0xA2, "shift": 0xA0, "alt": 0xA4, "win": 0x5B, "enter": 0x0D, "return": 0x0D, "tab": 0x09,
    "esc": 0x1B, "escape": 0x1B, "space": 0x20, "backspace": 0x08, "delete": 0x2E, "del": 0x2E, "insert": 0x2D,
    "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "printscreen": 0x2C, "volumeup": 0xAF, "volumedown": 0xAE, "mute": 0xAD, "playpause": 0xB3,
    "-": 0xBD, "=": 0xBB, "plus": 0xBB, "[": 0xDB, "]": 0xDD, "'": 0xDE, ";": 0xBA, "\\": 0xDC, ",": 0xBC, "/": 0xBF,
    ".": 0xBE, "`": 0xC0,
}
EXTENDED = {0x2D, 0x2E, 0x24, 0x23, 0x21, 0x22, 0x25, 0x26, 0x27, 0x28, 0x2C, 0x5B}
DOWN, UP = {"left": 0x02, "right": 0x08}, {"left": 0x04, "right": 0x10}


def key(vk: int = 0, up: bool = False, char: int = 0) -> INPUT:
    flags = (2 if up else 0) | (4 if char else 0) | (1 if vk in EXTENDED else 0)
    scan = char or user32.MapVirtualKeyW(vk, 0) & 0xFF
    return INPUT(type=1, ki=KEY(vk, scan, flags, 0, TAG))


def mouse(flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> INPUT:
    return INPUT(type=0, mi=MOUSE(dx, dy, data & 0xFFFFFFFF, flags, 0, TAG))


def move(x: float, y: float) -> INPUT:
    left, top, width, height = (user32.GetSystemMetrics(n) for n in (76, 77, 78, 79))
    return mouse(0xC001, round((x - left) * 65535 / (width - 1)), round((y - top) * 65535 / (height - 1)))


def send(*events: INPUT) -> None:
    if user32.SendInput(len(events), (INPUT * len(events))(*events), ctypes.sizeof(INPUT)) != len(events):
        raise OSError("Windows refused the input: the window in front may run as administrator")


def keys_of(combo: str) -> list:
    """'ctrl+shift+s' -> key codes. ValueError for a key that does not exist."""
    names = [n.strip() for n in combo.lower().split("+")]
    if bad := [n for n in names if n not in VK]:
        raise ValueError(f"unknown key {bad[0]!r}")
    return [VK[n] for n in names]


NUMBERS = {"click": 2, "double": 2, "right": 2, "move": 2, "drag": 4, "scroll": 3, "wait": 1, "screen": 1}
TEXTS = {"type", "press", "open", "say", "ask", "done"}
LABELLED = {"click", "double", "right"}  # may name what they click


def check(action, size: tuple, screens: int) -> str:
    """What is wrong with an action the model wrote, or ''."""
    if not isinstance(action, list) or not action or not isinstance(action[0], str):
        return "not an action"
    name, args = action[0], action[1:]
    if name in LABELLED and len(args) == 3 and isinstance(args[2], str):
        args = args[:2]
    if name in TEXTS:
        if len(args) != 1 or not isinstance(args[0], str):
            return f"{name} takes one text"
        if name == "press":
            try:
                keys_of(args[0])
            except ValueError as exc:
                return str(exc)
        return ""
    if name not in NUMBERS:
        return f"there is no action {name!r}"
    if len(args) != NUMBERS[name] or not all(type(a) in (int, float) and abs(a) < 1e6 for a in args):
        return f"{name} takes {NUMBERS[name]} numbers"
    if name == "screen" and args[0] not in range(1, screens + 1):
        return f"there are only {screens} screens"
    points = args[:NUMBERS[name] // 2 * 2] if name not in ("wait", "screen") else []
    if any(not 0 <= v <= size[i % 2] for i, v in enumerate(points)):
        return f"{name} is outside the {size[0]}x{size[1]} screenshot"
    return ""


class Stale(Exception):
    pass


class Terminal(Exception):
    pass


def arrive(x: float, y: float) -> None:
    """Point at a place in two steps: Roblox ignores a click after a single jump of the pointer."""
    send(move(x, y - 4))
    time.sleep(0.02)
    send(move(x, y))


class Hands(threading.Thread):
    """Carries out actions in order on its own thread. flush() drops everything that is waiting, at once."""

    def __init__(self, eyes: Eyes, apps: Apps, report):
        super().__init__(daemon=True)
        self.eyes, self.apps, self.report = eyes, apps, report  # report(action, error or None)
        self.todo: queue.Queue = queue.Queue()
        self.run_id = 0  # goes up with every flush: older actions are dropped
        self.trust_look = False  # the last look already failed on a changed spot: it is a video or an animation, so act
        self.terminal_ok = False
        self.started = 0.0  # when the last action began
        self.last_point = None

    def put(self, action: list, frame: Frame, run_id: int) -> None:
        self.todo.put((action, frame, run_id))

    def flush(self) -> None:
        self.run_id += 1

    def run(self) -> None:
        while True:
            action, frame, run_id = self.todo.get()
            try:
                if run_id == self.run_id:
                    self.started = time.monotonic()
                    self._do(action, frame, run_id)
                    self.report(action, None if run_id == self.run_id else InterruptedError("stopped partway, so check how far it got"))
            except Exception as exc:
                if run_id == self.run_id:
                    self.flush()  # what follows was planned on this one having worked
                    self.report(action, exc)
            finally:
                self.todo.task_done()

    def _sleep(self, seconds: float, run_id: int) -> bool:
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0 and run_id == self.run_id:
            time.sleep(min(left, 0.01))
        return run_id == self.run_id

    def _aim(self, frame: Frame, x: float, y: float) -> tuple:
        at = frame.to_desktop(x, y)
        # Where our own pointer already is, a change is only the button lighting up under it.
        spot = x / frame.size[0] * frame.img.shape[1], y / frame.size[1] * frame.img.shape[0]
        if not self.trust_look and at != self.last_point and covered(frame.img, self.eyes.latest().img, *spot):
            raise Stale(f"the screen changed at {x:.0f},{y:.0f} before the click")
        self.last_point = at
        return at

    def _do(self, action: list, frame: Frame, run_id: int) -> None:
        name, args = action[0], action[1:]
        if name in ("click", "double", "right"):
            button = "right" if name == "right" else "left"
            arrive(*self._aim(frame, *args[:2]))
            for _ in range(2 if name == "double" else 1):
                if not self._sleep(0.03, run_id):
                    return
                send(mouse(DOWN[button]))
                time.sleep(0.02)
                send(mouse(UP[button]))
        elif name == "move":
            send(move(*frame.to_desktop(*args)))
        elif name == "drag":
            (x1, y1), (x2, y2) = self._aim(frame, *args[:2]), frame.to_desktop(*args[2:])
            arrive(x1, y1)
            time.sleep(0.03)
            send(mouse(DOWN["left"]))
            try:
                for i in range(1, 16):
                    if not self._sleep(0.015, run_id):
                        return
                    send(move(x1 + (x2 - x1) * i / 15, y1 + (y2 - y1) * i / 15))
                time.sleep(0.05)
            finally:
                send(mouse(UP["left"]))
        elif name == "scroll":
            send(move(*frame.to_desktop(*args[:2])))
            time.sleep(0.02)
            send(mouse(0x0800, data=int(-args[2] * 120)))
        elif name in ("type", "press"):
            if not self.terminal_ok and runs_commands(user32.GetForegroundWindow()):
                raise Terminal(title(user32.GetForegroundWindow()))
            if name == "press":
                codes = keys_of(args[0])
                try:
                    send(*[key(vk) for vk in codes])
                    time.sleep(0.02)
                finally:
                    send(*[key(vk, up=True) for vk in reversed(codes)])
                time.sleep(0.03)
                return
            for char in args[0].replace("\r\n", "\n"):
                if char in "\n\t":
                    vk = VK["enter" if char == "\n" else "tab"]
                    send(key(vk), key(vk, up=True))
                else:
                    units = char.encode("utf-16-le")
                    codes = [units[i] | units[i + 1] << 8 for i in range(0, len(units), 2)]
                    send(*[key(char=c, up=up) for c in codes for up in (False, True)])
                # shortcut: 66 characters a second, because Notepad drops characters that come faster. Paste long texts if it matters.
                if not self._sleep(0.015, run_id):
                    return
        elif name == "wait":
            start, ms = time.monotonic(), min(args[0], 300000)
            while time.monotonic() - start < ms / 1000 and (ms >= 30000 or self.eyes.changed_at <= start + 0.05):
                if not self._sleep(0.02, run_id):
                    return
        elif name == "open":
            before, end = user32.GetForegroundWindow(), time.monotonic() + 2
            self.apps.open(args[0])
            going = self._sleep(0.3, run_id)
            while going and time.monotonic() < end:  # an app that starts is in front before it can be seen
                now = user32.GetForegroundWindow()
                if (now != before or args[0].lower() in title(now).lower()) and now in dict(windows()):
                    break
                going = self._sleep(0.05, run_id)
            if going:
                self.eyes.use(self.eyes.screen_of(user32.GetForegroundWindow()))
        elif name == "screen":
            self.eyes.use(int(args[0]))


# -- the real user -------------------------------------------------------------------------------
class KBHOOK(ctypes.Structure):
    _fields_ = [("vk", w.DWORD), ("scan", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", PTR)]


class MSHOOK(ctypes.Structure):
    _fields_ = [("pt", w.POINT), ("data", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", PTR)]


HOOK = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, w.WPARAM, w.LPARAM)
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOK, w.HINSTANCE, w.DWORD]
user32.SetWindowsHookExW.restype = w.HANDLE
user32.CallNextHookEx.argtypes = [w.HANDLE, ctypes.c_int, w.WPARAM, w.LPARAM]
user32.CallNextHookEx.restype = ctypes.c_ssize_t
kernel32.GetModuleHandleW.restype = w.HMODULE


class LASTINPUT(ctypes.Structure):
    _fields_ = [("size", w.UINT), ("tick", w.DWORD)]


def idle() -> float:
    """Seconds since the mouse or the keyboard was last touched. 0 while the owner is in our own window, maybe about to type."""
    if is_ours(user32.GetForegroundWindow()):
        return 0.0
    last = LASTINPUT(ctypes.sizeof(LASTINPUT))
    user32.GetLastInputInfo(ctypes.byref(last))
    return ((kernel32.GetTickCount() - last.tick) & 0xFFFFFFFF) / 1000


def escaped() -> bool:
    """Esc is down, or was pressed since the last call."""
    return bool(user32.GetAsyncKeyState(0x1B) & 0x8001)


def awake(on: bool) -> None:
    """While on, Windows does not sleep, turn the screen off or start the screen saver: the model would see nothing.
    It counts for the thread that calls it, which also has to turn it off."""
    kernel32.SetThreadExecutionState(0x80000003 if on else 0x80000000)  # ES_CONTINUOUS, with SYSTEM_REQUIRED and DISPLAY_REQUIRED


class Watch(threading.Thread):
    """Calls on_user(what) when the user touches the mouse or the keyboard. It only listens and blocks nothing.
    One is started for every run and stopped after it: a hook slows the mouse down a little, which games would feel."""

    NUDGE = 20  # pixels within 0.4 s: more than a bumped desk

    def __init__(self, on_user):
        super().__init__(daemon=True)
        self.on_user = on_user
        self.at, self.when, self.travel = None, 0.0, 0
        self.ready = threading.Event()
        self.error = ""

    def key(self, vk: int, tag: int) -> None:
        if tag != TAG and not 0xAD <= vk <= 0xB7:  # not the volume and media keys
            self.on_user("Esc" if vk == 0x1B else "you pressed a key")

    def mouse(self, moved: bool, x: int, y: int, tag: int) -> None:
        now = time.monotonic()
        if tag == TAG:
            self.at, self.travel = (x, y), 0
            return
        if not moved:
            return self.on_user("you used the mouse")
        if now - self.when > 0.4:
            self.travel = 0
        self.travel += abs(x - self.at[0]) + abs(y - self.at[1]) if self.at else 0
        self.at, self.when = (x, y), now
        if self.travel > self.NUDGE:
            self.travel = 0
            self.on_user("you moved the mouse")

    def run(self) -> None:
        def on_key(code, msg, ptr):
            if code >= 0 and msg in (0x100, 0x104):
                k = KBHOOK.from_address(ptr)
                self.key(k.vk, k.extra)
            return user32.CallNextHookEx(None, code, msg, ptr)

        def on_mouse(code, msg, ptr):
            if code >= 0 and msg in (0x200, 0x201, 0x204, 0x207, 0x20A, 0x20B, 0x20E):
                m = MSHOOK.from_address(ptr)
                self.mouse(msg == 0x200, m.pt.x, m.pt.y, m.extra)
            return user32.CallNextHookEx(None, code, msg, ptr)

        procs = HOOK(on_key), HOOK(on_mouse)  # kept alive by this frame
        module = kernel32.GetModuleHandleW(None)
        msg = w.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # creates the queue that stop() posts to
        hooks = [user32.SetWindowsHookExW(kind, proc, module, 0) for kind, proc in zip((13, 14), procs)]
        if not all(hooks):
            self.error = f"can't watch for your mouse and keyboard (Windows error {ctypes.get_last_error()})"
        self.ready.set()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass
        for hook in filter(None, hooks):
            user32.UnhookWindowsHookEx(w.HANDLE(hook))

    def stop(self) -> None:
        user32.PostThreadMessageW(self.native_id, 0x12, 0, 0)
