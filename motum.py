"""MotumRege: type or say what you want done, and a model does it on this computer."""

import ctypes
import logging
import os
import queue
import sys
import tempfile
import threading
from pathlib import Path

import brains

if sys.stderr is None:  # MotumRege.exe has no console, so an error that stops the app would leave no trace
    # shortcut: the file only grows, a few lines for each error. Trim it at the start if it ever gets big.
    sys.stderr = open(brains.HERE / "MotumRege.log", "a", buffering=1, encoding="utf-8")

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSettings, Qt, QTimer, QUrl
from PySide6.QtGui import QActionGroup, QColor, QDesktopServices, QIcon, QImage, QKeySequence, QLinearGradient, QPainter, QPainterPath, QPainterPathStroker, QPen, QPolygonF
from PySide6.QtNetwork import QLocalServer
from PySide6.QtWidgets import QAbstractButton, QApplication, QFileDialog, QFrame, QGraphicsDropShadowEffect, QLineEdit, QMenu, QPushButton, QTextEdit, QToolTip, QWidget

import update
import win
from agent import STOP, Agent, kinds
from voice import Voice

ICON = str(Path(__file__).with_name("MotumRege.ico"))
PLACE = str(brains.HERE / "MotumRege.ini")  # where the owner put the bar, the model they chose, and the last messages
EDGE, WIDTH, HEIGHT, NOTE = 14, 500, 52, 104  # the bar: room for its shadow, its size, and the most a message below it takes
MOST = 5  # files that go with one message: what fits in the bar and still leaves room for the words
STYLE = """
* { font-family: "Segoe UI Variable Text", "Segoe UI"; }
QLineEdit { background: transparent; border: none; color: #eef2fb; selection-background-color: #2f6bff; font-size: 16px;
            placeholder-text-color: #d3ddf4; }
QTextEdit { background: transparent; color: #e3e9f7; selection-background-color: #2f6bff; font-size: 13px; }
QScrollBar:vertical { background: transparent; width: 6px; }
QScrollBar::handle:vertical { background: #8fa6d8; border-radius: 3px; min-height: 16px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QPushButton { color: #eef2fb; background: #24355f; border: 1px solid #4a66a5; border-radius: 13px; padding: 0 14px; font-size: 13px; }
QPushButton:hover, QPushButton:focus { background: #2f6bff; border-color: #a9c8ff; }
QMenu { background: #101b39; color: #eef2fb; border: 1px solid #3a5288; padding: 5px; font-size: 13px; }
QMenu::item { padding: 6px 22px 6px 26px; border-radius: 5px; }
QMenu::item:selected { background: #2f6bff; }
QToolTip { background: #101b39; color: #eef2fb; border: 1px solid #3a5288; }
"""


# -- drawing -------------------------------------------------------------------------------------
def pointer(scale: float, soft: float) -> QPainterPath:
    """The arrow, around its middle. Its tip is at (-9, -9) * scale."""
    path = QPainterPath()
    path.addPolygon(QPolygonF([QPointF(x * scale, y * scale) for x, y in ((-9, -9), (10, -2.5), (1.8, 1.8), (-2.5, 10))]))
    path.closeSubpath()
    stroker = QPainterPathStroker(QPen(Qt.black, soft, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    return stroker.createStroke(path).united(path)


def gradient(top: float, bottom: float, *colours: str) -> QLinearGradient:
    g = QLinearGradient(0, top, 0, bottom)
    for i, colour in enumerate(colours):
        g.setColorAt(i / (len(colours) - 1), QColor(colour))
    return g


def glass(p: QPainter, box: QRectF, radius: float, border: str, *tint: str) -> None:
    """See-through, and just dark enough that white text can be read on it over a white page."""
    outside, inside = QPainterPath(), QPainterPath()
    outside.addRect(box.adjusted(-12, -12, 12, 12))
    inside.addRoundedRect(box, radius, radius)
    p.save()
    p.setClipPath(outside - inside)
    p.setPen(Qt.NoPen)
    for i in range(1, 9):
        p.setBrush(QColor(3, 8, 25, 7))
        p.drawRoundedRect(box.adjusted(-i, 2 - i, i, 2 + i), radius + i, radius + i)
    p.restore()
    p.setBrush(gradient(box.top(), box.bottom(), *tint))
    p.setPen(QPen(QColor(border), 1.2))
    p.drawRoundedRect(box, radius, radius)


def halo(widget: QWidget) -> None:
    """Keeps the letters readable over whatever shows through."""
    widget.setGraphicsEffect(QGraphicsDropShadowEffect(widget, blurRadius=9, offset=QPointF(0, 0), color=QColor("#0a1230")))


def draw_wave(p: QPainter, level: float | None) -> None:
    """level: None when the microphone is off, else 0 to 1."""
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#6d7fa8") if level is None else gradient(6, 28, "#8fdcff", "#3b82f6"))
    for i, height in enumerate((8, 16, 21, 13, 17, 9)):
        height = 5 if level is None else height * (0.55 + 0.6 * level)
        p.drawRoundedRect(QRectF(5 + i * 5.6, 17 - height / 2, 3.2, height), 1.6, 1.6)


def draw_go(p: QPainter) -> None:
    p.setBrush(QColor("#f0142450"))
    p.setPen(QPen(QColor("#6fb4f2"), 1.4))
    p.drawEllipse(QRectF(1, 1, 34, 34))
    p.translate(18, 18)
    p.fillPath(pointer(0.68, 3.4), QColor("white"))
    p.fillPath(pointer(0.68, 0.2), QColor("#2f7bff"))


def draw_clip(p: QPainter, holds: bool) -> None:
    """A paper clip. Bright while files are attached."""
    wire = QPainterPath(QPointF(8, 12))
    for step in ((8, 22), (8, 17, 10, 10, 180, 180), (18, 10.5), (11, 7, 7, 7, 0, 180), (11, 21.5), (11, 19.5, 4, 4, 180, 180), (15, 12)):
        (wire.lineTo if len(step) == 2 else wire.arcTo)(*step)
    p.translate(13, 17)
    p.rotate(40)
    p.translate(-13, -17)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor("#8fdcff" if holds else "#d3ddf4"), 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(wire)


def draw_file(p: QPainter, picture: QImage | None, kind: str, pointed: bool) -> None:
    """An attached file: its picture, or the letters of its kind. Under the pointer it shows the cross that takes it off."""
    box, shape = QRectF(1, 1, 28, 28), QPainterPath()
    shape.addRoundedRect(box, 7, 7)
    p.setClipPath(shape)
    p.fillRect(box, QColor("#24355f"))
    if picture:
        side = min(picture.width(), picture.height())
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(box, picture, QRectF((picture.width() - side) / 2, (picture.height() - side) / 2, side, side))
    else:
        font = p.font()
        font.setPixelSize(9)
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor("#eef2fb"))
        p.drawText(box, Qt.AlignCenter, kind)
    if pointed:
        p.fillRect(box, QColor(10, 18, 48, 200))
        p.setPen(QPen(QColor("white"), 1.8, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(11, 11), QPointF(19, 19))
        p.drawLine(QPointF(19, 11), QPointF(11, 19))
    p.setClipping(False)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor("#8fa6d8"), 1.2))
    p.drawRoundedRect(box, 7, 7)


class Button(QAbstractButton):
    """A button that draws itself. Tab reaches it, Space presses it."""

    def __init__(self, parent, name: str, size: tuple, draw, press):
        super().__init__(parent)
        self.draw = draw
        self.setFixedSize(*size)
        self.setFocusPolicy(Qt.TabFocus)
        self.name(name)
        self.clicked.connect(press)

    def name(self, name: str) -> None:
        self.setAccessibleName(name)
        self.setToolTip(name)

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(0, 0, 0, 1))  # so that a click between the lines counts too
        p.save()
        self.draw(p)
        p.restore()
        if self.hasFocus():
            p.setPen(QPen(QColor("white"), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 10, 10)


# -- the bar -------------------------------------------------------------------------------------
def reachable(place, screens: list) -> bool:
    """Whether enough of the bar would be on a monitor there to see and grab it."""
    return isinstance(place, QPoint) and any(
        screen.intersects(QRect(place.x() + EDGE + 20, place.y() + EDGE + 15, WIDTH - 40, HEIGHT - 30)) for screen in screens)


def chosen(settings: QSettings) -> str:
    """The model the owner chose last, or the first one when there is none or it is gone from the list."""
    label = settings.value("model")
    return label if label in list(brains.MODELS) else next(iter(brains.MODELS))


class Bar(QWidget):
    """Always on top, see-through around its shapes, and left out of the pictures the model gets."""

    def __init__(self):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet(STYLE)
        self.setFixedSize(WIDTH + 2 * EDGE, HEIGHT + NOTE + 2 * EDGE + 14)
        self.hwnd = int(self.winId())
        if not win.user32.SetWindowDisplayAffinity(win.w.HWND(self.hwnd), 0x11):
            raise OSError("Windows does not let this window be hidden from the model")

        self.setWindowTitle("MotumRege")
        self.setWindowIcon(QIcon(ICON))
        self.pill = QRectF(EDGE, EDGE, WIDTH, HEIGHT)
        self.news: queue.Queue = queue.Queue()
        self.settings = QSettings(PLACE, QSettings.IniFormat)
        self.agent = Agent(lambda kind, text: self.news.put((kind, text)), chosen(self.settings))
        self.voice, self.was_running, self.state = None, False, "idle"
        self.front = win.user32.GetForegroundWindow()  # before this bar takes its place
        self.task = ""
        self.pressed_at, self.lift = None, 0

        self.words = QLineEdit(self)
        self.words.setAccessibleName("What to do")
        self.words.returnPressed.connect(self.submit)
        halo(self.words)
        self.wave = Button(self, "", (42, 34), lambda p: draw_wave(p, self.loudness()), self.toggle_mic)
        self.wave.move(EDGE + WIDTH - 62, EDGE + 9)
        self.go = Button(self, "Start", (36, 36), draw_go, self.press)
        self.go.move(EDGE + WIDTH - 25, EDGE + HEIGHT - 26)
        picture = QIcon(ICON)
        self.logo = Button(self, "", (32, 32), lambda p: picture.paint(p, 1, 1, 30, 30), self.open_menu)
        self.logo.move(EDGE + 12, EDGE + 10)
        self.files, self.pasted = [], 0  # (path, its button) of what goes with the next message, and how many pictures were pasted
        self.clip = Button(self, "Attach files. You can also paste them, or drop them on the bar", (26, 34),
                           lambda p: draw_clip(p, bool(self.files)), self.browse)
        self.clip.move(EDGE + WIDTH - 88, EDGE + 9)
        self.setAcceptDrops(True)
        self.arrange()
        self.note = QTextEdit(self, readOnly=True, frameShape=QFrame.NoFrame, horizontalScrollBarPolicy=Qt.ScrollBarAlwaysOff)
        self.note.setAccessibleName("Answer")
        self.note.document().setDocumentMargin(0)
        halo(self.note)
        self.panel = QRectF()
        self.answers = [QPushButton(self) for _ in range(2)]
        for button in self.answers:
            button.clicked.connect(lambda _=False, b=button: self.answer(b.text()))
        for part in (self, self.words, self.wave, self.go, self.logo, self.clip):
            part.installEventFilter(self)

        self.sent, self.back, self.typed = self.settings.value("sent", [], type=list), 0, ""  # back: how many messages ago the bar shows
        place, area = self.settings.value("place"), QApplication.primaryScreen().availableGeometry()
        if not reachable(place, [screen.geometry() for screen in QApplication.screens()]):
            place = QPoint(area.center().x() - self.width() // 2, area.bottom() - self.height() - 70)
        self.move(place)
        self.mic_changed()
        self.about("")
        self.show_state("idle", "")
        self.show()
        for which, size in ((0, 16), (1, 256)):  # Qt sets a 32-pixel icon, which docks stretch until it is blurry
            icon = win.user32.LoadImageW(None, ICON, 1, size, size, 0x10)
            win.user32.SendMessageW(win.w.HWND(self.hwnd), 0x80, win.w.WPARAM(which), win.w.LPARAM(icon))
        self.activateWindow()
        self.words.setFocus()
        self.agent.start()
        self.caller = None  # task.py, while its task runs
        self.door = QLocalServer(self, socketOptions=QLocalServer.UserAccessOption)  # for programs of this Windows user only
        self.door.newConnection.connect(self.visit)
        self.door.listen("MotumRege")
        self.clock = QTimer(self, interval=33)
        self.clock.timeout.connect(self.tick)
        self.clock.start()
        self.newest, self.fetched = "", False  # the tag of a newer release, and whether it is here and waits for the bar to close
        self.daily = QTimer(self, interval=24 * 3600 * 1000)  # a bar that stays open for days hears of a release too
        self.daily.timeout.connect(self.look_for_newer)
        self.daily.start()
        self.look_for_newer()

    def untouchable(self, on: bool) -> None:
        """While the agent works, its clicks go through to what is behind, and closing an app does not put us in front."""
        style, flags = win.user32.GetWindowLongW(win.w.HWND(self.hwnd), -20), 0x08080020
        win.user32.SetWindowLongW(win.w.HWND(self.hwnd), -20, ctypes.c_long(style | flags if on else style & ~0x08000020))

    # -- what it shows ---------------------------------------------------------------------------
    def show_state(self, state: str, text: str) -> None:
        old, self.state = self.state, state
        running = state == "running"
        if running or old == "running":
            self.words.setText(self.task if running else "")
            self.words.setCursorPosition(0)  # a long task shows its beginning
        self.words.setReadOnly(running)
        self.words.setPlaceholderText({"paused": "Say what to change, or continue", "asking": "Your answer"}.get(state, "What should I do?"))
        self.go.name({"paused": "Continue", "asking": "Answer"}.get(state, "Start"))
        self.untouchable(running)
        self.tell_owner(f"Paused: {text}" if state == "paused" else text,
                        {"paused": ("Continue", "Stop"), "asking": ("Yes", "No") if self.agent.need[0] or kinds(text) else ("Stop",)}.get(state, ()))

    def tell_owner(self, text: str, answers: tuple = ()) -> None:
        """The message below the bar. '' takes it away."""
        self.note.setPlainText(text)
        right = EDGE + WIDTH - 44
        for button, name in zip(self.answers, answers + ("",) * 2):
            button.setText(name)
            button.setVisible(bool(name))
        for button in reversed(self.answers[:len(answers)]):
            button.resize(button.sizeHint().width(), 26)
            right -= button.width() + 6
            button.move(right, EDGE + HEIGHT + 22)
        wide = right - EDGE - 28 if answers else WIDTH - 72
        self.note.document().setTextWidth(wide)
        tall = min(round(self.note.document().size().height()) + 2, NOTE - 20)  # what does not fit can be scrolled
        tall = max(tall, 26) if answers else tall
        self.note.setGeometry(EDGE + 16, EDGE + HEIGHT + 24, wide, tall)
        self.note.setVisible(bool(text))
        self.panel = QRectF(EDGE, EDGE + HEIGHT + 14, WIDTH - 36, tall + 20) if text else QRectF()
        self.step_up()
        self.update()

    def step_up(self) -> None:
        """Low on the screen, the bar moves up while it has a message, so that the buttons below it can be reached."""
        home = self.y() + self.lift
        self.lift = max(0, home + round(self.panel.bottom()) + EDGE - self.screen().availableGeometry().bottom()) if self.panel else 0
        self.move(self.x(), home - self.lift)

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        waiting = self.state in ("paused", "asking")
        glass(p, self.pill, HEIGHT / 2, "#ffc861" if waiting else "#8c6f9be0", "#a0121f42", "#a80a1230")
        if self.panel:
            glass(p, self.panel, 16, "#8c6f9be0", "#c4121f42", "#c80a1230")  # sentences need a darker one

    def about(self, text: str) -> None:
        model = " ".join(self.agent.label.split())
        self.logo.name(f"{model}. Click to change the model or quit" + (f"\n{text}" if text else ""))

    # -- the files that go with a message --------------------------------------------------------
    def arrange(self) -> None:
        """The attached files sit before the words, which get the room that is left."""
        for i, (_, chip) in enumerate(self.files):
            chip.move(EDGE + 50 + i * 33, EDGE + 11)
        left = EDGE + 56 + len(self.files) * 33
        self.words.setGeometry(left, EDGE + 8, EDGE + WIDTH - 98 - left, HEIGHT - 16)
        self.clip.update()

    def attach(self, paths: list) -> None:
        for path in map(os.path.normpath, paths):
            if path in [old for old, _ in self.files]:
                continue
            if len(self.files) == MOST:
                QToolTip.showText(self.clip.mapToGlobal(QPoint(0, 34)), f"The bar holds {MOST} files. For more, name their folder in your message.", self.clip)
                break
            name, img = Path(path).name, win.picture(path, 60)
            picture = None if img is None else QImage(img.data, img.shape[1], img.shape[0], img.strides[0], QImage.Format_BGR888).copy()
            chip = Button(self, f"{name}. Click to take it off", (30, 30), None, lambda _=False, path=path: (self.detach([path]), self.words.setFocus()))
            chip.draw = lambda p, chip=chip, picture=picture, kind=(Path(path).suffix[1:] or name)[:4].upper(): draw_file(p, picture, kind, chip.underMouse())
            chip.setAttribute(Qt.WA_Hover)  # paints again when the pointer comes and goes
            chip.installEventFilter(self)
            chip.show()
            self.files.append((path, chip))
        self.arrange()

    def detach(self, paths: list) -> None:
        """Takes these files off the bar again."""
        for file in [file for file in self.files if file[0] in paths]:
            self.files.remove(file)
            file[1].hide()
            file[1].deleteLater()
        self.arrange()

    def take(self, data) -> bool:
        """Attaches the files in what was pasted or dropped, or else its picture. False when it has neither: text goes into the words."""
        paths = [url.toLocalFile() for url in data.urls() if url.isLocalFile()]
        if not paths and data.hasImage() and not data.hasText():  # copied cells are text and a picture: they stay text
            self.pasted += 1
            # shortcut: the pictures stay in the temp folder. Every start uses the same names again, so they do not add up.
            path = Path(tempfile.gettempdir(), "MotumRege", f"pasted-{self.pasted}.png")  # a file, so that the model can upload it
            path.parent.mkdir(exist_ok=True)
            if QImage(data.imageData()).save(str(path)):
                paths = [str(path)]
        self.attach(paths)
        return bool(paths)

    def browse(self) -> None:
        self.attach(QFileDialog.getOpenFileNames(self, "Attach files")[0])

    # -- what the owner does ---------------------------------------------------------------------
    def submit(self) -> None:
        text = self.words.text().strip()
        if text and self.state != "running":
            self.remember(text)
            self.tell(text)

    def remember(self, text: str) -> None:
        if text.lower().strip(" .!,") not in STOP:
            self.sent = [*(old for old in self.sent if old != text), text][-10:]
            self.settings.setValue("sent", self.sent)

    def recall(self, step: int) -> None:
        """Up goes to an older message, Down to a newer one and at last to what was being typed."""
        if not self.back:
            self.typed = self.words.text()
        self.back = min(max(self.back + step, 0), len(self.sent))
        self.words.setText(self.sent[-self.back] if self.back else self.typed)

    def press(self) -> None:
        if self.words.text().strip():
            self.submit()
        elif self.state == "paused":
            self.tell("")

    def answer(self, name: str) -> None:
        if name == "Stop":
            self.agent.end()
        else:
            self.tell("" if name == "Continue" else name.lower())

    def tell(self, text: str, by_owner: bool = True) -> None:
        if win.is_ours(win.user32.GetForegroundWindow()):
            # The keyboard goes back to the app you were in, or to the next one if that was closed, or to the desktop
            for hwnd in (self.front, *(hwnd for hwnd, _ in win.windows()), win.user32.GetShellWindow()):
                try:
                    win.bring_forward(hwnd)
                    break
                except OSError:
                    pass
        self.words.clear()
        self.back = 0
        if self.state == "idle":
            self.task = text
        files = [path for path, _ in self.files] if by_owner and text.lower().strip(" .!,") not in STOP else []
        self.agent.tell(text, by_owner, files)
        self.detach(files)

    def pick(self, label: str) -> None:
        self.agent.use(label)
        self.settings.setValue("model", label)
        self.about("")
        if self.state in ("idle", "paused"):  # what the bar says may be about the old model
            self.show_state(self.state, "you changed the model" if self.state == "paused" else "")

    def open_menu(self) -> None:
        menu = QMenu(self)
        group = QActionGroup(menu)
        for label in brains.MODELS:
            action = group.addAction(menu.addAction(" ".join(label.split())))
            action.setCheckable(True)
            action.setChecked(label == self.agent.label)
            action.triggered.connect(lambda _=False, name=label: self.pick(name))
        menu.addSeparator()
        menu.addAction("How to set up", lambda: QDesktopServices.openUrl(QUrl("https://github.com/gfmileo/MotumRege#set-up")))
        if self.newest:
            menu.addAction(f"Update to {self.newest}", self.upgrade)
        menu.addAction("Quit", self.close)
        menu.exec(self.logo.mapToGlobal(self.logo.rect().bottomLeft()))

    # -- a newer version ---------------------------------------------------------------------------
    def look_for_newer(self) -> None:
        threading.Thread(target=lambda: self.news.put(("newer", update.newer())), daemon=True).start()

    def upgrade(self) -> None:
        """Gets the newer version while the bar stays usable. When it is here and no task runs, the bar closes and the new one opens."""
        tag, self.newest = self.newest, ""  # the menu offers it again only if this fails

        def get():
            try:
                update.fetch(tag)
                self.news.put(("fetched", ""))
            except Exception as exc:
                logging.exception("the update failed")
                self.news.put(("newer", tag))
                self.news.put(("error", f"The update did not work: {exc}. Try again from the menu, or download it from {update.RELEASES}"))

        threading.Thread(target=get, daemon=True).start()
        if self.state == "idle":  # a question and its buttons stay
            self.tell_owner(f"Getting MotumRege {tag}: about 140 MB. Then the bar closes and the new one opens.")

    def eventFilter(self, part, event) -> bool:
        """Dragging any part of the bar moves it. A click still does what that part does. Up and Down bring sent messages back.
        Files and pictures that are pasted or dropped are attached."""
        if part is self.words and event.type() == QEvent.KeyPress and self.state != "running":
            if event.key() in (Qt.Key_Up, Qt.Key_Down):
                self.recall(1 if event.key() == Qt.Key_Up else -1)
                return True
            if event.matches(QKeySequence.Paste) and self.take(QApplication.clipboard().mimeData()):
                return True
        if event.type() in (QEvent.DragEnter, QEvent.DragMove, QEvent.Drop) and any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()
            if event.type() == QEvent.Drop:
                self.take(event.mimeData())
                self.activateWindow()  # so that the words can be typed next
                self.words.setFocus()
            return True
        if event.type() == QEvent.MouseButtonPress:
            self.pressed_at = event.globalPosition()
        elif event.type() == QEvent.MouseMove and event.buttons() == Qt.LeftButton:
            if self.pressed_at and (moved := event.globalPosition() - self.pressed_at).manhattanLength() >= QApplication.startDragDistance():
                self.pressed_at, self.lift = None, 0
                self.move(self.pos() + moved.toPoint())  # stay under the spot that was grabbed
                if isinstance(part, Button):
                    part.setDown(False)  # letting go is not a click
                self.windowHandle().startSystemMove()
            return True  # and selects no text
        elif event.type() == QEvent.MouseButtonRelease and self.pressed_at is None:
            self.settings.setValue("place", self.pos())
            self.step_up()
        return False

    def closeEvent(self, event) -> None:
        self.clock.stop()
        self.agent.pause("closing")
        if self.agent.brain:
            self.agent.brain.close()
        QApplication.quit()

    # -- tasks from other programs ---------------------------------------------------------------
    def visit(self) -> None:
        """task.py brings a task and hears how it goes. When it leaves early, the task stops."""
        caller = self.door.nextPendingConnection()
        caller.readyRead.connect(lambda: self.hire(caller))
        caller.disconnected.connect(lambda: self.left(caller))

    def hire(self, caller) -> None:
        if not caller.canReadLine():
            return
        task = bytes(caller.readLine()).decode(errors="replace").strip()
        if self.caller or self.state != "idle":
            caller.write(b"busy: MotumRege has another task. Finish or stop that one in the bar first.\n")
            caller.disconnectFromServer()
            return
        self.caller = caller
        self.tell(task, by_owner=False)

    def left(self, caller) -> None:
        if caller is self.caller:
            self.caller = None
            self.agent.end()
        caller.deleteLater()

    def report(self, kind: str, text: str) -> None:
        self.caller.write(f"{kind}: {' '.join(text.split())}\n".encode())
        if kind == "idle":
            caller, self.caller = self.caller, None
            caller.disconnectFromServer()

    # -- voice and news --------------------------------------------------------------------------
    def loudness(self) -> float | None:
        return min(self.voice.level * 14, 1) if self.voice else None

    def mic_changed(self) -> None:
        self.wave.name("Microphone on. Click to turn it off" if self.voice else "Microphone off. Click to talk")
        self.wave.update()

    def toggle_mic(self) -> None:
        if self.voice:
            self.voice.stopped.set()
            self.voice = None
        else:
            self.voice = Voice(self.on_speech, lambda text: self.news.put(("heard", text)),
                               lambda text: self.news.put(("mic error", text)))
            self.voice.start()
        self.mic_changed()

    def on_speech(self) -> None:
        self.was_running = self.agent.pause("listening")

    def tick(self) -> None:
        front = win.user32.GetForegroundWindow()
        if front and not win.is_ours(front):
            self.front = front
        while not self.news.empty():
            kind, text = self.news.get()
            if self.caller and kind in ("say", "asking", "paused", "idle"):
                self.report(kind, text)
            if kind in ("idle", "running", "paused", "asking"):
                self.show_state(kind, text)
            elif kind == "say":
                self.tell_owner(text)
            elif kind == "error" and self.state != "asking":  # a question stays until it is answered
                self.tell_owner(text, ("Continue", "Stop") if self.state == "paused" else ())
            elif kind == "look":
                self.about(text)
            elif kind == "heard" and (text or self.was_running):  # nothing understood: go on as before
                if text:
                    self.remember(text)
                self.tell(text)
            elif kind == "mic error":
                self.tell_owner(text)
                self.voice = None
                self.mic_changed()
            elif kind == "newer" and text:
                self.newest = text
                if self.state == "idle" and not self.note.toPlainText():  # it takes no answer away
                    self.tell_owner(f"MotumRege {text} is out. To get it, click the picture on the left and choose “Update to {text}”.")
            elif kind == "fetched":
                self.fetched = True
        if self.fetched and self.state == "idle":  # a task that began meanwhile finishes first
            update.swap()
            self.close()
        if self.voice:
            self.wave.update()


if __name__ == "__main__":
    logging.basicConfig(format="%(asctime)s %(message)s")  # to sys.stderr, which is the log file when there is no console
    app = QApplication(sys.argv)
    bar = Bar()
    sys.exit(app.exec())
