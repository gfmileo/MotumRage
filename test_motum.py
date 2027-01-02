"""Run: .venv\\Scripts\\python test_motum.py      Moves no mouse and calls no model."""

import logging
import pathlib
import queue
import tempfile
import threading
import time
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np
from PySide6.QtCore import QMimeData, QPoint, QRect, QSettings, QUrl
from PySide6.QtGui import QImage

import agent
import brains
import motum
import task
import update
import win
from agent import Agent, Reader, kinds, risk

logging.disable()  # the errors these tests cause on purpose would fill the output

def frame(shade=200):
    return win.Frame(np.full((720, 1280, 3), shade, np.uint8), 0.0, 1, (2560, 419, 2560, 1440))


class FakeEyes:
    count, changed_at = 2, 0.0

    def __init__(self):
        self.now = frame()

    def start(self): pass
    def settle(self, since): pass
    def latest(self): return self.now
    def use(self, screen): self.screen = screen
    def screen_of(self, hwnd): return {10: 1, 20: 2}.get(hwnd, 1)


class FakeHands(win.Hands):
    def __init__(self, eyes):
        super().__init__(eyes, None, None)
        self.did, self.slow, self.fail = [], 0, None

    def _do(self, action, seen, run_id):
        if action[0] == "click":
            self._aim(seen, *action[1:3])
        if self.fail:
            error, self.fail = self.fail, None
            raise error
        if self._sleep(self.slow, run_id):
            self.did.append(action)


class FakeBrain:
    """Plays one reply per look. A reply is a list of pieces; a function in it is called."""

    grid = 0

    def __init__(self, replies):
        self.replies, self.cancelled, self.prompts, self.pictures = list(replies), threading.Event(), [], []

    def reset(self): self.cancelled.clear()
    def cancel(self): self.cancelled.set()
    def close(self): pass

    def ask(self, text, jpeg, on_text, pictures=()):
        self.prompts.append(text)
        self.pictures.append(len(pictures))
        for piece in self.replies.pop(0):
            piece() if callable(piece) else on_text(piece)
        return not self.cancelled.is_set()


class FakeWatch:
    error, ready = "", threading.Event()
    ready.set()

    def __init__(self, on_user): pass
    def start(self): pass
    def stop(self): pass


class AgentTest(unittest.TestCase):
    def make(self, *replies):
        self.seen, eyes = [], FakeEyes()
        self.brain, self.hands = FakeBrain(replies), FakeHands(eyes)
        self.agent = Agent(lambda *news: self.seen.append(news), "fake", eyes, self.hands, FakeWatch, lambda *_: self.brain)
        self.agent.idle, self.agent.escaped = lambda: self.rest, lambda: self.esc
        self.rest, self.esc, self.woke = 0.0, False, []
        self.agent.awake = self.woke.append
        self.agent.start()
        return self.agent

    def until(self, state, text=""):
        end = time.time() + 5
        while time.time() < end:
            if self.agent.state == state and any(k == state and text in t for k, t in self.seen):
                return
            time.sleep(0.005)
        self.fail(f"never {state} {text!r}: {self.seen}")

    def test_acts_then_checks_then_done(self):
        self.make(['["click", 10,', ' 20]\n["type", "hi"]\n["done", "early"]'], ['["done", "saved"]'])
        self.agent.tell("save it")
        self.until("idle", "saved")
        self.assertEqual(self.hands.did, [["click", 10, 20], ["type", "hi"]])
        self.assertIn("done was ignored", self.brain.prompts[1])

    def test_pause_drops_what_is_waiting_and_goes_on_later(self):
        self.make(['["type", "a"]["type", "b"]', lambda: time.sleep(0.05), lambda: self.agent._touched("Esc"), '["type", "c"]'],
                  ['["done", "ok"]'])
        self.hands.slow = 0.2
        self.agent.tell("go")
        self.until("paused", "Esc")
        time.sleep(0.4)
        self.assertEqual(self.hands.did, [])
        self.agent.tell("but in blue")
        self.until("idle", "ok")
        self.assertIn("The owner added: but in blue", self.brain.prompts[1])

    def touched(self):
        touch = lambda: self.agent._touched("you used the mouse")
        self.make([touch], ['["done", "ok"]'])
        self.agent.tell("go")
        self.until("paused", "you used the mouse")
        time.sleep(0.25)
        self.assertEqual(self.agent.state, "paused")  # the owner is still at it

    def test_goes_on_when_the_owner_lets_go(self):
        self.touched()
        self.rest = 3.0
        self.until("idle", "ok")

    def test_stays_paused_after_esc_or_stop(self):
        for stop in (lambda: setattr(self, "esc", True), lambda: self.agent.tell("Stop."), lambda: self.agent.pause("listening")):
            self.touched()
            stop()
            time.sleep(0.25)
            self.esc, self.rest = False, 3.0
            time.sleep(0.25)
            self.assertEqual(self.agent.state, "paused")
        self.touched()
        self.assertTrue(self.agent.pause("listening"))  # so that a cough does not end the task

    def test_a_changed_spot_is_not_clicked_twice_in_a_row(self):
        def popup(): self.agent.eyes.now = frame(20)
        self.make([popup, '["click", 10, 20]["type", "secret"]'], [lambda: setattr(self.agent.eyes, "now", frame(200)),
                  '["click", 10, 20]'], ['["done", "ok"]'])
        self.agent.tell("go")
        self.until("idle", "ok")
        self.assertEqual(self.hands.did, [["click", 10, 20]])  # the second time it is an animation, so it acts
        self.assertIn("the screen changed at 10,20", self.brain.prompts[1])

    def test_interrupted_typing_is_not_reported_as_done(self):
        self.make(['["type", "a long text"]', lambda: time.sleep(0.1), lambda: self.agent.tell("Stop.")], ['["done", "ok"]'])
        self.hands.slow = 0.3
        self.agent.tell("go")
        self.until("paused")
        time.sleep(0.3)
        self.assertEqual(self.agent.state, "paused")  # "stop" is not something to go on with
        self.agent.tell("")
        self.until("idle", "ok")
        self.assertIn('NOT done: ["type", "a long text"]: stopped partway', self.brain.prompts[1])
        self.assertNotIn("\ndone:", self.brain.prompts[1])

    def test_asks_and_passes_the_answer_on(self):
        self.make(['["ask", "Send it?"]["type", "x"]'], ['["done", "sent"]'])
        self.agent.tell("mail Dana")
        self.until("asking", "Send it?")
        self.agent.tell("yes")
        self.until("idle", "sent")
        self.assertEqual(self.hands.did, [])
        self.assertIn('You asked "Send it?" and the owner answered: yes', self.brain.prompts[1])

    def test_terminal_needs_the_owner(self):
        for answer, allowed in (("yes", True), ("no", False)):
            self.make(['["type", "dir"]'], ['["done", "ok"]'])
            self.hands.fail = win.Terminal("PowerShell")
            self.agent.tell("go")
            self.until("asking", "PowerShell")
            self.agent.tell(answer)
            self.until("idle", "ok")
            self.assertIs(self.hands.terminal_ok, allowed)

    def test_a_terminal_the_owner_named_needs_no_answer(self):
        for text, by_owner, allowed in (("run dir in PowerShell", True, True), ("run dir in PowerShell", False, False), ("run dir", True, False),
                                        ("do it, but not in the terminal", True, False)):
            self.make(['["done", "ok"]'])
            self.agent.tell(text, by_owner)
            self.until("idle", "ok")
            self.assertIs(self.hands.terminal_ok, allowed, text)

    def test_sends_without_asking_and_one_yes_lasts_for_the_task(self):
        send, delete = '["click", 10, 20, "Send button"]', '["click", 10, 20, "Delete button"]'
        self.make([send + delete], [delete + delete], ['["done", "ok"]'], [delete], ['["done", "fine"]'])
        self.agent.tell("answer Dana and tidy up")
        self.until("asking", "Clicking Delete button. Yes counts")
        self.assertEqual(len(self.hands.did), 1)
        self.agent.tell("yes")
        self.until("idle", "ok")
        self.assertEqual(len(self.hands.did), 3)
        self.seen.clear()
        self.agent.tell("the next task")
        self.until("asking", "Clicking Delete button")

    def test_what_the_model_asked_is_not_asked_again(self):
        order = '["click", 10, 20, "Place order"]'
        for answer, did in (("yes", 1), ("you decide", 0)):
            self.make(['["ask", "Shall I place the order for $12?"]'], [order], [order])
            self.agent.tell("get me the blue mug")
            self.until("asking", "$12")
            self.agent.tell(answer)
            self.until("asking", "Clicking Place order")  # a second order is a new question
            self.assertEqual(len(self.hands.did), did, answer)

    def test_paying_needs_the_owner_each_time(self):
        send = '["click", 10, 20, "Pay now"]'
        self.make([f'["type", "hi"]{send}["type", "x"]'], [send], [send], ['["done", "ok"]'])
        self.agent.tell("fill it in")
        self.until("asking", "Clicking Pay now")
        self.assertEqual(self.hands.did, [["type", "hi"]])
        self.agent.tell("yes")
        self.until("asking", "Clicking Pay now")
        end = time.time() + 3
        while len(self.brain.prompts) < 3 and time.time() < end:
            time.sleep(0.005)
        self.assertEqual(self.hands.did, [["type", "hi"], ["click", 10, 20, "Pay now"]])  # allowed once, not for good
        while self.agent.state != "asking" and time.time() < end:
            time.sleep(0.005)
        self.agent.tell("no")
        self.until("idle", "ok")
        self.assertEqual(len(self.hands.did), 2)
        self.assertIn("does NOT allow to pay", self.brain.prompts[3])

    def test_a_task_from_another_program_can_not_allow_a_deletion(self):
        self.make(['["click", 10, 20, "Send button"]["click", 10, 20, "Delete button"]'], ['["done", "ok"]'])
        self.agent.tell("send it to Dana and delete the old one", by_owner=False)
        self.until("asking", "Clicking Delete button")
        self.assertEqual(self.hands.did, [["click", 10, 20, "Send button"]])

    def test_end_drops_a_task_that_has_not_begun(self):
        self.make(['["done", "ok"]'])
        ready, go_on = self.agent._ready, threading.Event()
        self.agent._ready = lambda: (go_on.wait(3), ready())
        self.agent.said.put(None)  # keeps the agent busy, as when the model is still starting
        time.sleep(0.2)
        self.agent.tell("go")
        self.agent.end()
        go_on.set()
        time.sleep(0.3)
        self.assertEqual((self.agent.state, self.brain.prompts), ("idle", []))

    def test_stop_with_nothing_to_stop_is_answered(self):
        self.make()
        self.agent.tell("Stop.")
        self.until("idle", "Nothing to stop")

    def test_end_gives_the_task_up(self):
        self.make(['["ask", "Which one?"]'], ['["done", "ok"]'])
        self.agent.tell("first")
        self.until("asking")
        self.agent.end()
        self.until("idle", "Stopped")
        self.agent.tell("second")
        self.until("idle", "ok")
        self.assertTrue(self.brain.prompts[1].startswith("Task: second\n"))

    def test_open_ends_the_reply(self):
        self.make(['["open", "Notepad"]["type", "into the wrong window"]'], ['["done", "ok"]'])
        self.agent.tell("go")
        self.until("idle", "ok")
        self.assertEqual(self.hands.did, [["open", "Notepad"]])

    def test_a_long_task_errors_and_silence_do_not_stop_it(self):
        def fail(): raise brains.BrainError("no answer for 60 s")
        self.make(["I can't"], ["hm"], ["hm"], [fail], *[['["wait", 1]']] * 400, ['["type", "a"]', fail], ['["done", "ok"]'])
        with mock.patch.object(agent, "RETRY", (0,)):
            self.agent.tell("go")
            self.until("idle", "ok")
        self.assertEqual([text for kind, text in self.seen if kind in ("paused", "asking")], [])
        self.assertEqual([text for kind, text in self.seen if kind == "say"], [
            "Trying again in 0 s: fake wrote no action three times in a row", *["Trying again in 0 s: no answer for 60 s"] * 2])
        self.assertIn("done: [\"type\", \"a\"]", self.brain.prompts[-1])  # the new conversation knows how far it got

    def test_a_task_for_the_whole_night_keeps_its_notes_the_time_and_the_computer_awake(self):
        during = []
        # 43 looks: with 2 to a conversation, the last one opens a new conversation, long after the note left "So far"
        self.make(['["say", "row 1 is fine"]["wait", 1]'], [lambda: during.extend(self.woke), '["wait", 1]'], *[['["wait", 1]']] * 40,
                  ['["done", "ok"]'], ['["done", "next"]'])
        with mock.patch.object(agent, "LOOKS_PER_CONVERSATION", 2):
            self.agent.tell("check the rows until 7")
            self.until("idle", "ok")
        end = time.time() + 5
        while len(self.woke) < 2 and time.time() < end:
            time.sleep(0.005)
        self.assertEqual((during, self.woke), ([True], [True, False]))
        first, _, third, *_, last = self.brain.prompts
        self.assertRegex(first, r"\nIt is \w+ \d\d \w+, \d\d:\d\d\. You began this task 0 h 0 min ago\.\n")
        self.assertNotIn("Your notes", first + third)  # "So far" still holds it there
        self.assertIn("You said: row 1 is fine", third)
        self.assertNotIn("You said: row 1 is fine", last)
        self.assertIn("Task: check the rows until 7\nYour notes from earlier in this task:\nrow 1 is fine\nSo far:\n", last)
        with mock.patch.object(agent, "NOTES", 12):  # the oldest go when they get too many
            for note in ("12345678", "abcdefgh"):
                self.agent._take(["say", note], frame(), 0, dict(over=False))
        self.assertEqual(self.agent.notes, ["abcdefgh"])
        self.agent.tell("something else")  # a new task starts without them
        self.until("idle", "next")
        self.assertEqual(self.agent.notes, [])
        self.assertNotIn("Your notes", self.brain.prompts[-1])

    def test_the_owner_can_stop_it_while_it_waits_to_try_again(self):
        def fail(): raise brains.BrainError("offline")
        self.make([fail], ['["done", "ok"]'])
        with mock.patch.object(agent, "RETRY", (60,)):
            self.agent.tell("go")
            end = time.time() + 5
            while not any("Trying again in 60 s: offline" in text for _, text in self.seen) and time.time() < end:
                time.sleep(0.005)
            self.agent._touched("Esc")
            self.until("paused", "Esc")
            time.sleep(0.2)
            self.assertEqual((self.agent.state, self.seen[-1][0]), ("paused", "paused"))
            self.agent.tell("")
            self.until("idle", "ok")

    def test_the_model_gets_what_the_owner_attached(self):
        def fail(): raise brains.BrainError("offline")
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(agent, "RETRY", (0,)):
            photo, notes, book, second = (str(pathlib.Path(folder, name)) for name in ("phöto.png", "notes.txt", "book.pdf", "second.jpg"))
            for path in (photo, second):
                cv2.imencode(pathlib.Path(path).suffix, frame().img)[1].tofile(path)
            pathlib.Path(notes).write_text("buy milk\n" + "x" * agent.BEGINNING, encoding="utf-8")
            pathlib.Path(book).write_bytes(b"%PDF\xff\x00")
            self.make([fail], ['["wait", 1]'], ['["ask", "Which one?"]'], ['["done", "ok"]'], ['["done", "next"]'])
            self.agent.tell("post these", files=[photo, notes, book])
            self.until("asking", "Which one?")
            self.agent.tell("this one", files=[second])
            self.until("idle", "ok")
            self.agent.tell("something else")
            self.until("idle", "next")
        failed, first, later, answered, other = self.brain.prompts
        self.assertEqual(self.brain.pictures, [1, 1, 0, 1, 0])  # a new conversation gets them again, the same one only what is new
        for prompt in (failed, first):
            self.assertIn(f"Attached by the owner: {photo} | {notes} | {book}\nPicture 1 is {photo}\nThe last picture is the screenshot.\n"
                          f"{notes} begins:\nbuy milk\n", prompt)
            self.assertIn("x\n--- the file goes on\n", prompt)
            self.assertNotIn("%PDF", prompt)
        self.assertIn(f"Attached by the owner: {photo} | {notes} | {book}\n", later)
        self.assertNotIn("begins:", later + answered)
        self.assertIn(f"Attached by the owner: {photo} | {notes} | {book} | {second}\nPicture 1 is {second}\nThe last picture", answered)
        self.assertIn(f"the owner answered: this one\nThe owner attached: {second}\n", answered)
        self.assertNotIn("Attached", other)

    def test_a_model_that_reaches_for_its_own_tools_is_stopped(self):
        def fail(): raise brains.Unsafe("Codex tried to use a tool")
        self.make([fail])
        self.agent.tell("go")
        self.until("paused", "Codex tried")

    def test_a_program_that_is_not_ready_stops_only_a_task_that_has_not_begun(self):
        def fail(): raise brains.NotReady("Codex is not signed in")
        self.make([fail], ['["wait", 1]'], [fail], ['["done", "ok"]'])
        with mock.patch.object(agent, "RETRY", (0,)):
            self.agent.tell("go")
            self.until("paused", "Codex is not signed in")
            self.assertFalse(self.agent.touched)  # it does not go on by itself, so the message stays
            self.agent.tell("")
            self.until("idle", "ok")
        self.assertEqual([text for kind, text in self.seen if kind == "say"], ["Trying again in 0 s: Codex is not signed in"])


class PartsTest(unittest.TestCase):
    def test_reader(self):
        r = Reader()
        self.assertEqual(r.feed('```json\n["type", "a]b[c'), [])
        self.assertEqual(r.feed('"]'), [["type", "a]b[c"]])
        self.assertEqual(r.feed('\n["click", 1 2]\n["wait", 5]'), ['["click", 1 2]', ["wait", 5]])

    def test_check(self):
        for good in (["click", 0, 720], ["click", 5, 5, "Save"], ["drag", 1, 2, 3, 4], ["scroll", 5, 5, -3], ["press", "ctrl+shift+s"], ["screen", 2],
                     ["wait", 5000], ["type", ""]):
            self.assertEqual(win.check(good, (1280, 720), 2), "", good)
        for bad in ("x", [], [1], ["click", 1], ["click", 1, 721], ["click", -1, 5], ["click", 1, 2, 3], ["move", 1, 2, "x"], ["click", "1", 5], ["click", True, 5],
                    ["click", float("nan"), 5], ["screen", 3], ["screen", 1.5], ["press", "ctrl+banana"], ["type", 5], ["run", "calc"]):
            self.assertNotEqual(win.check(bad, (1280, 720), 2), "", bad)

    def test_risk(self):
        click = lambda label: ["click", 1, 2, label]
        for owner, action, word in (
            ("reply to Dana", click("Send"), ""), ("send it to Dana", click("Send"), ""),
            ("write it but don't send it", click("Send"), "send"), ("fill it in, do not yet submit", click("Submit form"), "send"),
            ("get the mug", click("Submit your order"), "pay"), ("get the mug", click("Order history"), ""), ("buy the mug", click("Buy now"), ""),
            ("answer it, but do not send", ["press", "Ctrl+Return"], "send"), ("x", ["press", "shift+delete"], "delete"),
            ("clean my inbox", click("Delete all"), "delete"), ("open it", click("Post title field"), ""), ("x", ["click", 1, 2], ""),
            ("answer it", ["press", "Ctrl+Return"], ""), ("x", ["press", "ctrl+s"], ""), ("x", ["type", "delete"], ""),
        ):
            self.assertEqual(risk(action, owner, owner), word, (owner, action))
        self.assertEqual((kinds("Place the order for $12?"), kinds("Which colour?")), ({"pay"}, set()))

    def test_picture_to_desktop(self):
        self.assertEqual(frame().to_desktop(640, 360), (3840, 1139))
        self.assertEqual(replace(frame(), grid=1000).to_desktop(500, 500), (3840, 1139))

    def test_a_model_that_counts_to_1000(self):
        eyes = FakeEyes()
        hands, seen = FakeHands(eyes), replace(frame(), grid=1000)
        eyes.now = frame()
        eyes.now.img[350:370, 620:660] = 0  # something appeared in the middle
        with self.assertRaises(win.Stale):
            hands._aim(seen, 500, 500)
        self.assertEqual(hands._aim(seen, 900, 900), (4864, 1715))
        self.assertEqual(brains.Agy("m", "", "a {places} b").system, f"a {brains.PLACES[1000]} b")

    def test_a_new_user_is_told_what_to_do(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(brains, "WORK", pathlib.Path(folder)), \
                mock.patch.object(brains.shutil, "which", return_value=None):
            for label, (command, *_) in brains.MODELS.items():
                name, login = brains.PROGRAMS[command]
                with self.assertRaisesRegex(brains.NotReady, f"{name} is not installed.*How to set up"):
                    brains.make(label, "").reset()
                told = brains.explain("Not logged in · Please run /login", brains.make(label, "").command)
                self.assertIsInstance(told, brains.NotReady)
                self.assertTrue(str(told).startswith(f"{name} is not signed in. Open PowerShell and run: {login}\n"))  # a long error can't hide it
        for said in ("The 'm' model is not supported when using Codex with a ChatGPT account.", "Unknown model ID: m",
                     "There's an issue with the selected model (m). It may not exist or you may not have access to it."):
            told = brains.explain(said, "codex")
            self.assertIsInstance(told, brains.NotReady)
            self.assertIn("pick another one", str(told))
        self.assertNotIsInstance(brains.explain({"message": "offline"}, "claude"), brains.NotReady)

    def test_agy_leaves_no_screenshots_or_tasks(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(brains, "HERE", pathlib.Path(folder)):
            home = pathlib.Path(folder, "agy_home", "antigravity-cli")
            (home / "brain").mkdir(parents=True)
            (home / "annotations").mkdir()
            for name in ("brain/screenshot.jpg", "annotations/title.pbtxt", "conversation_summaries.db", "conversation_summaries.db-wal", "installation_id"):
                (home / name).write_text("x")
            brains.Agy("m", "", "").close()
            self.assertEqual([path.name for path in home.iterdir()], ["installation_id"])

    def test_the_bar_comes_back_only_where_it_can_be_seen(self):
        left, right = QRect(0, 0, 2560, 1440), QRect(2560, 419, 2560, 1440)
        for place, screens, seen in ((QPoint(900, 1200), [left], True), (QPoint(3000, 700), [left, right], True), (QPoint(-300, 5), [left], True),
                                     (QPoint(3000, 700), [left], False), (QPoint(9000, 9000), [left, right], False), (None, [left], False), ("x", [left], False)):
            self.assertEqual(motum.reachable(place, screens), seen, place)

    def test_the_chosen_model_is_kept(self):
        with tempfile.TemporaryDirectory() as folder:
            store = lambda: QSettings(str(pathlib.Path(folder, "bar.ini")), QSettings.IniFormat)
            first = next(iter(brains.MODELS))
            self.assertEqual(motum.chosen(store()), first)
            for saved, label in (*((label, label) for label in brains.MODELS), ("gone", first), (["a", "b"], first)):
                settings = store()
                settings.setValue("model", saved)
                settings.sync()
                self.assertEqual(motum.chosen(store()), label)
            del settings

    def test_picking_a_model_takes_the_message_about_the_old_one_away(self):
        for state, shown in (("idle", [""]), ("paused", ["you changed the model"]), ("asking", []), ("running", [])):
            bar = mock.Mock(state=state)
            motum.Bar.pick(bar, "Astra 6.3 low")
            bar.agent.use.assert_called_once_with("Astra 6.3 low")
            self.assertEqual(bar.show_state.call_args_list, [mock.call(state, text) for text in shown], state)

    def test_an_error_takes_no_buttons_and_no_question_away(self):
        for state, shown in (("idle", [()]), ("paused", [("Continue", "Stop")]), ("asking", [])):
            bar = mock.Mock(state=state, voice=None, caller=None, news=queue.Queue(), fetched=False)
            bar.news.put(("error", "offline"))
            with mock.patch.object(win.user32, "GetForegroundWindow", lambda: 0):
                motum.Bar.tick(bar)
            self.assertEqual(bar.tell_owner.call_args_list, [mock.call("offline", buttons) for buttons in shown], state)

    def test_only_a_release_looks_for_a_newer_one(self):
        reply = mock.MagicMock()
        with mock.patch.object(update.urllib.request, "urlopen", return_value=reply) as asked:
            for mine, went_to, found in (("v1.9.3", "/tag/v1.10.0", "v1.10.0"), ("v1.10.0", "/tag/v1.10.0", ""), ("v2.0.0", "/tag/v1.10.0", ""),
                                         ("v1.0.0", "/tag/nightly", ""), ("v1.0.0", "", "")):  # the last: no release yet
                reply.__enter__.return_value.url = update.RELEASES + went_to
                with mock.patch.object(update, "mine", return_value=mine):
                    self.assertEqual(update.newer(), found, (mine, went_to))
            asked.side_effect = OSError("offline")
            with mock.patch.object(update, "mine", return_value="v1.0.0"):
                self.assertEqual(update.newer(), "")
            asked.reset_mock()
            for mine in ("own build", "main", ""):
                with mock.patch.object(update, "mine", return_value=mine):
                    self.assertEqual(update.newer(), "")
            asked.assert_not_called()  # what is no release asks nobody
        self.assertEqual(update.mine(), "")  # and the source is none

    def test_an_update_is_offered_and_waits_for_a_task_to_finish(self):
        with mock.patch.object(win.user32, "GetForegroundWindow", lambda: 0), mock.patch.object(update, "swap") as swap:
            bar = mock.Mock(state="idle", voice=None, caller=None, news=queue.Queue(), newest="", fetched=False)
            bar.note.toPlainText.return_value = ""
            bar.news.put(("newer", "v9.0.0"))
            motum.Bar.tick(bar)
            self.assertIn("Update to v9.0.0", bar.tell_owner.call_args[0][0])

            bar = mock.Mock(state="running", voice=None, caller=None, news=queue.Queue(), newest="", fetched=False)
            for news in (("newer", ""), ("newer", "v9.0.0"), ("fetched", "")):
                bar.news.put(news)
            motum.Bar.tick(bar)
            self.assertEqual(bar.newest, "v9.0.0")
            bar.tell_owner.assert_not_called()  # it says nothing over a task
            swap.assert_not_called()
            bar.state = "idle"
            motum.Bar.tick(bar)
            swap.assert_called_once()
            bar.close.assert_called_once()

        bar = mock.Mock(state="idle", news=queue.Queue(), newest="v9.0.0")
        with mock.patch.object(update, "fetch", side_effect=OSError("offline")):
            motum.Bar.upgrade(bar)
            self.assertEqual([bar.news.get(timeout=5)[0] for _ in range(2)], ["newer", "error"])  # the menu offers it again

    def test_up_brings_the_last_ten_messages_back(self):
        with tempfile.TemporaryDirectory() as folder:
            store = lambda: QSettings(str(pathlib.Path(folder, "bar.ini")), QSettings.IniFormat)
            line = SimpleNamespace(now="half", text=lambda: line.now, setText=lambda text: setattr(line, "now", text))
            bar = SimpleNamespace(words=line, settings=store(), sent=[], back=0, typed="")
            messages = ["one, two; é"] + [f"message {n}" for n in range(11)] + ["message 5", "Stop."]
            for i, text in enumerate(messages):
                motum.Bar.remember(bar, text)
                bar.settings.sync()
                if i in (0, len(messages) - 1):  # a list of one is where an ini file goes wrong
                    self.assertEqual(store().value("sent", [], type=list), bar.sent)
            self.assertEqual(bar.sent, [f"message {n}" for n in (1, 2, 3, 4, 6, 7, 8, 9, 10, 5)])
            shown = []
            for step in (-1, 1, 1, -1, -1, *[1] * 12):
                motum.Bar.recall(bar, step)
                shown.append(line.now)
            self.assertEqual(shown[:5], ["half", "message 5", "message 10", "message 5", "half"])
            self.assertEqual(shown[-3:], ["message 1"] * 3)
            del bar.settings

    def test_open_looks_at_the_monitor_the_window_is_on(self):
        # 30 is an app that starts: in front, but not to be seen yet
        for fronts, screen in (([10, 10, 20], 2), ([10, 10, 10, 30, 30, 20], 2), ([20, 20], 2), ([20, 20, 10], 1)):
            eyes, fronts = FakeEyes(), list(fronts)
            hands = win.Hands(eyes, mock.Mock(), None)
            with mock.patch.object(win, "title", {10: "Notepad", 20: "Order form", 30: "Order form"}.get), \
                    mock.patch.object(win, "windows", lambda: [(10, "Notepad"), (20, "Order form")]), \
                    mock.patch.object(win.user32, "GetForegroundWindow", lambda: fronts.pop(0) if len(fronts) > 1 else fronts[0]):
                hands._do(["open", "order form" if screen == 2 else "notepad"], frame(), hands.run_id)
            self.assertEqual(eyes.screen, screen)

    def test_eyes_stay_on_their_monitor_when_another_is_switched_off(self):
        plugged = ["big", "small"]
        factory = SimpleNamespace(outputs=[])
        factory.__init__ = lambda: setattr(factory, "outputs", [[SimpleNamespace(devicename=name) for name in plugged]])
        factory.__init__()
        dxcam = SimpleNamespace(output_info=lambda: "\n".join(plugged), **{"__factory": factory})
        with mock.patch.object(win, "dxcam", dxcam):
            eyes = win.Eyes()
            eyes.use(2)
            for gone, screen, count in (("big", 1, 1), ("small", 1, 0)):  # then the one it looks at, which leaves none
                plugged.remove(gone)
                eyes.recount()
                self.assertEqual((eyes.screen, eyes.count), (screen, count))
            plugged[:] = ["big", "small"]
            eyes.recount()
            self.assertEqual((eyes.screen, eyes.count), (1, 2))

    def test_only_pictures_and_texts_are_read(self):
        with tempfile.TemporaryDirectory() as folder:
            wide, film, broken, gone, text = (str(pathlib.Path(folder, name)) for name in ("wide é.PNG", "film.mp4", "broken.jpg", "gone.png", "t.txt"))
            cv2.imencode(".png", np.zeros((100, 3000, 3), np.uint8))[1].tofile(wide)
            for path in (film, broken):
                pathlib.Path(path).write_bytes(b"\x00\x01 not a picture")
            self.assertEqual((win.picture(wide).shape, win.picture(wide, 60).shape), ((43, 1280, 3), (2, 60, 3)))
            self.assertEqual([win.picture(path) for path in (film, broken, gone, folder)], [None] * 4)
            self.assertEqual([agent.beginning(path) for path in (wide, film, gone, folder)], [""] * 4)
            for encoding, read in (("utf-8-sig", "héllo\nyou"), ("cp1252", "")):
                pathlib.Path(text).write_text("héllo\nyou", encoding=encoding)
                self.assertEqual(agent.beginning(text), read, encoding)

    def test_pasted_files_and_pictures_are_attached_and_text_is_not(self):
        files, words, shot, cells, link = (QMimeData() for _ in range(5))
        files.setUrls([QUrl.fromLocalFile("C:/a b/é.pdf"), QUrl("https://example.com/x.png")])
        words.setText("hello")
        link.setUrls([QUrl("https://example.com/x.png")])
        for data in (shot, cells):
            data.setImageData(QImage(40, 20, QImage.Format_RGB32))
        cells.setText("1\t2")
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(motum.tempfile, "gettempdir", lambda: folder):
            bar, saved = SimpleNamespace(pasted=0, attach=mock.Mock()), str(pathlib.Path(folder, "MotumRege", "pasted-1.png"))
            self.assertEqual([motum.Bar.take(bar, data) for data in (files, words, shot, cells, link)], [True, False, True, False, False])
            self.assertEqual(bar.attach.call_args_list, [mock.call(paths) for paths in (["C:/a b/é.pdf"], [], [saved], [], [])])
            self.assertEqual(win.picture(saved).shape, (20, 40, 3))  # a real file, which the model can see and upload

    def test_real_user_is_told_from_our_own_input(self):
        heard = []
        watch = win.Watch(heard.append)
        watch.mouse(True, 500, 500, win.TAG)
        watch.mouse(False, 500, 500, win.TAG)
        watch.key(0x41, win.TAG)
        watch.key(0xAF, 0)
        watch.mouse(True, 503, 500, 0)
        self.assertEqual(heard, [])
        watch.mouse(True, 530, 500, 0)
        watch.key(0x1B, 0)
        watch.mouse(False, 530, 500, 0)
        self.assertEqual(heard, ["you moved the mouse", "Esc", "you used the mouse"])

    def test_a_task_never_opens_a_second_bar(self):
        for listed, opened in ((b"MotumRege.exe   24156 Console", 0), (b"INFO: No tasks are running", 1)):
            with mock.patch.object(task, "open", side_effect=FileNotFoundError, create=True), mock.patch.object(task.time, "sleep"), \
                    mock.patch.object(task.subprocess, "run", return_value=mock.Mock(stdout=listed)), \
                    mock.patch.object(task.subprocess, "Popen") as popen, self.assertRaises(SystemExit):
                task.connect()
            self.assertEqual(popen.call_count, opened)

    def test_only_a_long_wait_lasts_while_the_screen_changes(self):
        clock = SimpleNamespace(now=100.0)
        hands = win.Hands(SimpleNamespace(changed_at=1e9), None, None)
        hands._sleep = lambda seconds, run_id: not setattr(clock, "now", clock.now + 1)
        with mock.patch.object(win.time, "monotonic", lambda: clock.now):
            for ms, seconds in ((29999, 0), (30000, 30), (999999, 300)):
                start = clock.now
                hands._do(["wait", ms], frame(), hands.run_id)
                self.assertEqual(clock.now - start, seconds, ms)

    def test_windows_is_asked_to_stay_awake(self):
        win.awake(True)
        self.assertEqual(win.kernel32.SetThreadExecutionState(0x80000000) & 0xFFFFFFFF, 0x80000003)  # it answers with what was set before

    def test_open_takes_no_paths_or_commands(self):
        apps = win.Apps.__new__(win.Apps)
        for name in (r"C:\Windows\System32\cmd.exe", "file:///C:/x", "ms-settings:privacy", "no such app here"):
            with self.assertRaises(ValueError):
                apps.open(name)


if __name__ == "__main__":
    unittest.main()
