"""The models, each reached through its own command line and login.

Every brain keeps one CLI process warm and streams its reply:
    ask(text, jpeg, on_text)  blocks until the reply ends, calling on_text for every piece of it
    cancel()                  from any thread: ask() returns at once and the conversation is dropped
    reset()                   start a fresh conversation
"""

import base64
import contextlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent  # packaged: beside MotumRege.exe
WORK = HERE / "work"  # an empty folder for the CLIs, so they pick up no project files
NO_WINDOW = 0x08000000
SILENCE_S = 60

# label -> (driver, model, effort). The first one is the default: the quickest to finish a small form.
MODELS = {
    "Claude  Sonnet low": ("claude", "sonnet", "low"),
    "Claude  Opus low": ("claude", "opus", "low"),
    "Claude  Fable 5.2 low": ("claude", "claude-fable-5-2", "low"),
    "Claude  Haiku": ("claude", "haiku", ""),
    "AGY  Helium low": ("agy", "gemini-helium-low", ""),
    "Astra 6.3 low": ("codex", "gpt-6.3-astra", "low"),
}


# command -> its name, and how to sign in
PROGRAMS = {
    "claude": ("Claude Code", "claude auth login"),
    "agy": ("The Antigravity command line", "agy login"),
    "codex": ("Codex", "codex login"),
}


class BrainError(RuntimeError):
    pass


class NotReady(BrainError):
    """Not installed, not signed in, or no right to use the model: the owner has to do something first."""


class Unsafe(BrainError):
    """The model could act behind the app's back. Every other error but NotReady is tried again."""


def make(label: str, system: str) -> "Brain":
    kind, model, effort = MODELS[label]
    return {"agy": Agy, "claude": Claude, "codex": Codex}[kind](model, effort, system)


PLACES = {
    0: "x and y are pixels of the screenshot.",
    1000: "x and y go from 0 to 1000: 0,0 is the top left corner of the screenshot and 1000,1000 the bottom right.",
}


class Brain:
    command: str  # a key of PROGRAMS
    grid = 0  # how the model counts: see PLACES
    secret_env = ()  # prefixes of variables the CLI must not see, such as those that switch it from the login to a paid API key

    def __init__(self, model: str, effort: str, system: str):
        self.model, self.effort, self.system = model, effort, system.replace("{places}", PLACES[self.grid])
        self.proc = None
        self.inbox: queue.Queue = queue.Queue()
        self.errors: list[str] = []
        self.next_id = 0
        self.cancelled = threading.Event()
        self.write_lock = threading.Lock()

    # -- process ---------------------------------------------------------------------------------
    def _env(self) -> dict:
        return {k: v for k, v in os.environ.items() if not k.upper().startswith(self.secret_env)}

    def _spawn(self, argv: list) -> None:
        self.close()
        WORK.mkdir(exist_ok=True)
        self.inbox, self.errors = queue.Queue(), []
        self.proc = subprocess.Popen(
            argv, cwd=WORK, env=self._env(), creationflags=NO_WINDOW,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        threading.Thread(target=self._pump, args=(self.proc, self.inbox), daemon=True).start()
        threading.Thread(target=self._pump_errors, args=(self.proc, self.errors), daemon=True).start()

    @staticmethod
    def _pump(proc, inbox) -> None:
        for raw in proc.stdout:
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if isinstance(msg, dict):
                inbox.put(msg)
        inbox.put(None)

    @staticmethod
    def _pump_errors(proc, errors) -> None:
        for raw in proc.stderr:
            errors.append(re.sub(r"\x1b\[[\d;]*m", "", raw.decode("utf-8", "replace")).strip())
            del errors[:-5]

    def _send(self, obj: dict) -> None:
        with self.write_lock:
            try:
                self.proc.stdin.write(json.dumps(obj).encode() + b"\n")
                self.proc.stdin.flush()
            except (OSError, ValueError, AttributeError) as exc:
                raise BrainError(f"the CLI stopped: {' '.join(self.errors[-2:]) or exc}") from exc

    def _read(self) -> dict | None:
        """The next message, or None once cancelled."""
        for _ in range(SILENCE_S * 20):
            if self.cancelled.is_set():
                return None
            try:
                msg = self.inbox.get(timeout=0.05)
            except queue.Empty:
                continue
            if msg is None:
                self.inbox.put(None)
                raise BrainError(f"the CLI stopped: {' '.join(self.errors[-2:])[-300:]}")
            return msg
        raise BrainError(f"no answer for {SILENCE_S} s")

    def _request(self, method: str, params: dict) -> int:
        self.next_id += 1
        self._send({"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params})
        return self.next_id

    def _call(self, method: str, params: dict) -> dict:
        rid = self._request(method, params)
        while (msg := self._read()) is not None:
            if "method" in msg:
                self._refuse(msg)
            elif msg.get("id") == rid:
                if "error" in msg:
                    raise explain(msg["error"], self.command)
                return msg.get("result") or {}
        raise BrainError("cancelled")

    def _refuse(self, msg: dict) -> None:
        """The CLI asks to use a tool or touch a file: always no."""
        if "id" in msg:
            self._send({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": "denied"}})

    # -- what the app uses -----------------------------------------------------------------------
    def reset(self) -> None:
        raise NotImplementedError

    def _turn(self, text: str, images: list, on_text) -> None:
        raise NotImplementedError

    def ask(self, text: str, jpeg: bytes, on_text, pictures=()) -> bool:
        """False when cancelled. pictures: JPEGs the owner attached, which the model gets before the screenshot."""
        self._turn(text, [base64.b64encode(image).decode() for image in (*pictures, jpeg)], on_text)
        return not self.cancelled.is_set()

    def cancel(self) -> None:
        self.cancelled.set()

    def close(self) -> None:
        proc, self.proc = self.proc, None
        if proc and proc.poll() is None:
            # /T: agy starts helper processes that outlive it
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, creationflags=NO_WINDOW)


def missing(command: str) -> NotReady:
    return NotReady(f"{PROGRAMS[command][0]} is not installed. Click the picture on the left and choose “How to set up”, or the model of a "
                    "program you have. If you just installed it, quit MotumRege and open it again.")


def explain(error, command: str) -> BrainError:
    text = str(error.get("message") or error) if isinstance(error, dict) else str(error)
    low, (name, login) = text.lower(), PROGRAMS[command]
    if any(w in low for w in ("not supported when using codex", "issue with the selected model", "unknown model")):  # as each of them says it
        return NotReady(f"{name} refuses this model. Click the picture on the left and pick another one.\n(It said: {text[:200]})")
    if any(w in low for w in ("log in", "login", "sign in", "authenticat", "unauthorized")):
        return NotReady(f"{name} is not signed in. Open PowerShell and run: {login}\n(It said: {text[:200]})")
    return BrainError(text[:300])


def npm_exe(name: str, pattern: str) -> str:
    """The real .exe behind an npm wrapper: the .cmd wrappers can't be driven over pipes reliably."""
    if found := shutil.which(f"{name}.exe"):
        return found
    if wrapper := shutil.which(name):
        if exe := next((Path(wrapper).parent / "node_modules").glob(pattern), None):
            return str(exe)
    raise missing(name)


class Claude(Brain):
    command = "claude"
    # Only the mark of a surrounding Claude Code. Its terms do not allow an app to block a way of signing in, so API keys stay.
    secret_env = ("CLAUDECODE",)

    def reset(self) -> None:
        self.cancelled.clear()
        argv = [
            npm_exe("claude", "@anthropic-ai/claude-code/bin/claude.exe"),
            "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
            "--include-partial-messages", "--no-session-persistence", "--safe-mode", "--strict-mcp-config",
            "--disable-slash-commands", "--tools", "", "--system-prompt", self.system, "--model", self.model,
        ]
        self._spawn(argv + (["--effort", self.effort] if self.effort else []))

    def _turn(self, text, images, on_text) -> None:
        self._send({"type": "user", "message": {"role": "user", "content": [
            *({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": image}} for image in images),
            {"type": "text", "text": text},
        ]}})
        while (msg := self._read()) is not None:
            if msg.get("type") == "stream_event":
                delta = msg["event"].get("delta") or {}
                if delta.get("type") == "text_delta":
                    on_text(delta["text"])
            elif msg.get("type") == "result":
                if msg.get("is_error"):
                    raise explain(msg.get("result") or msg.get("subtype"), self.command)
                return


class Agy(Brain):
    command = "agy"
    grid = 1000  # Gemini's own way. Asked for pixels, it still answered like this in 3 of 10 tries, and clicked the wrong things
    secret_env = ("GEMINI_API_KEY", "GOOGLE_API_KEY")
    sid = None

    def close(self) -> None:
        super().close()
        # agy saves every screenshot and task it gets and has no switch against that. Starting closes first, so a crash is cleaned up too.
        kept = [HERE / "agy_home" / "antigravity-cli" / name for name in (
            "brain", "conversations", "implicit", "media_cas", "log", "annotations",
            "conversation_summaries.db", "conversation_summaries.db-wal", "conversation_summaries.db-shm")]
        end = time.monotonic() + 3
        while any(path.exists() for path in kept) and time.monotonic() < end:  # its files stay locked for a moment
            for path in kept:
                if path.is_dir():
                    shutil.rmtree(path, ignore_errors=True)
                else:
                    with contextlib.suppress(OSError):
                        path.unlink()
            time.sleep(0.05)

    def reset(self) -> None:
        self.cancelled.clear()
        if self.proc is None or self.proc.poll() is not None:
            agent = WORK / ".agents" / "agents" / "motum.md"
            agent.parent.mkdir(parents=True, exist_ok=True)
            agent.write_text(
                "---\nname: motum\ndescription: Screen control.\nmainAgent: true\nsubagent: false\n"
                f"excludeDefaultComponents: true\ntools: []\n---\n\n{self.system}\n", encoding="utf-8")
            exe = shutil.which("agy")
            if not exe:
                raise missing("agy")
            self._spawn([
                exe, "acp", "--stdio", "--include-default-customizations=false", "--sandbox", "--disable-telemetry",
                "--gemini-dir", str(HERE / "agy_home"), "--agent", "motum",
            ])
            self._call("initialize", {
                "protocolVersion": 1, "clientInfo": {"name": "motumrege", "version": "1"},
                "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False},
            })
        elif self.sid:
            self._send({"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": self.sid}})
        self.sid = self._call("session/new", {"cwd": str(WORK), "mcpServers": []})["sessionId"]
        self._call("session/set_model", {"sessionId": self.sid, "modelId": self.model})

    def _turn(self, text, images, on_text) -> None:
        rid = self._request("session/prompt", {"sessionId": self.sid, "prompt": [
            *({"type": "image", "mimeType": "image/jpeg", "data": image} for image in images), {"type": "text", "text": text}]})
        while (msg := self._read()) is not None:
            if msg.get("id") == rid and "method" not in msg:
                if "error" in msg:
                    raise explain(msg["error"], self.command)
                return
            self._refuse(msg)
            params = msg.get("params") or {}
            update = params.get("update") or {}
            if params.get("sessionId") == self.sid and update.get("sessionUpdate") == "agent_message_chunk":
                on_text(update["content"].get("text") or "")


class Codex(Brain):
    command = "codex"
    secret_env = ("OPENAI_", "CODEX_API_KEY")
    # Everything that could act on the computer behind the app's back. The user's own Codex settings may allow it all.
    OFF = {
        "shell_tool", "unified_exec", "apps", "plugins", "browser_use", "browser_use_external", "computer_use",
        "in_app_browser", "image_generation", "view_image", "multi_agent", "multi_agent_v2", "memories", "hooks", "goals",
        "sleep_tool", "tool_suggest", "web_search_request", "web_search_cached", "standalone_web_search",
        "skill_mcp_dependency_install", "request_permissions_tool", "code_mode", "code_mode_host", "code_mode_only",
    }
    QUIET = ("agents.enabled", "skills.include_instructions", "include_permissions_instructions",
             "include_environment_context", "include_collaboration_mode_instructions")
    ALLOWED = {"userMessage", "agentMessage", "reasoning", "plan", "contextCompaction"}
    thread = None

    def _output(self, *argv) -> str:
        done = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20,
                              stdin=subprocess.DEVNULL, env=self._env(), creationflags=NO_WINDOW)
        if done.returncode:
            raise BrainError(f"codex: {done.stderr.strip()[-200:]}")
        return done.stdout

    def _argv(self) -> list:
        exe = npm_exe("codex", "@openai/codex/node_modules/@openai/codex-win32-*/vendor/*/*/codex.exe")
        features = {line.split()[0] for line in self._output(exe, "features", "list").splitlines() if line.strip()}
        if "shell_tool" not in features:
            raise Unsafe("this Codex can't turn its shell off, so it is not used")
        off = [x for f in sorted(self.OFF & features) for x in ("--disable", f)]
        argv = [exe, "app-server", *off, "-c", 'web_search="disabled"']
        for server in json.loads(self._output(exe, *off, "mcp", "list", "--json")):
            if not re.fullmatch(r"[\w-]+", server["name"]):
                raise Unsafe(f"can't turn off the Codex MCP server {server['name']!r}: rename it")
            argv += ["-c", f"mcp_servers.{server['name']}.enabled=false"]
        for setting in self.QUIET:
            argv += ["-c", f"{setting}=false"]
        return argv

    def reset(self) -> None:
        self.cancelled.clear()
        if self.proc is None or self.proc.poll() is not None:
            self._spawn(self._argv())
            self._call("initialize", {"clientInfo": {"name": "motumrege", "title": "MotumRege", "version": "1"}})
            self._send({"method": "initialized"})
            if not self._call("account/read", {}).get("account"):
                raise NotReady("Codex is not signed in. Open PowerShell and run: codex login")
            servers = self._call("mcpServerStatus/list", {"detail": "toolsAndAuthOnly"})
            if servers.get("nextCursor") or any(s.get("tools") for s in servers["data"]):
                self.close()
                raise Unsafe("a Codex MCP server is still on, so Codex is not used")
        self.thread = self._call("thread/start", {
            "model": self.model, "sandbox": "read-only", "approvalPolicy": "never", "ephemeral": True, "cwd": str(WORK),
            "baseInstructions": f"{self.system}\nIgnore AGENTS.md files: they are about other work.",
            "config": {"model_reasoning_effort": self.effort} if self.effort else {},
        })["thread"]["id"]

    def _turn(self, text, images, on_text) -> None:
        rid = self._request("turn/start", {"threadId": self.thread, "input": [
            *({"type": "image", "url": f"data:image/jpeg;base64,{image}"} for image in images), {"type": "text", "text": text}]})
        turn = None
        while (msg := self._read()) is not None:
            method, params = msg.get("method"), msg.get("params") or {}
            if not method:
                if msg.get("id") == rid:
                    if "error" in msg:
                        raise explain(msg["error"], self.command)
                    turn = msg["result"]["turn"]["id"]
                continue
            self._refuse(msg)
            if params.get("threadId") != self.thread:
                continue
            if method == "item/started" and params["item"].get("type") not in self.ALLOWED:
                self.close()  # it found a tool that was not turned off
                raise Unsafe(f"Codex tried to use a tool ({params['item'].get('type')}), so it was stopped")
            if method == "item/agentMessage/delta":
                on_text(params.get("delta") or "")
            elif method == "item/completed" and params["item"].get("type") == "agentMessage":
                on_text("\n")
            elif method == "turn/completed":
                if params["turn"].get("status") == "failed":
                    raise explain(params["turn"].get("error") or "failed", self.command)
                return
        if turn:  # cancelled: stop spending the plan on it
            self._request("turn/interrupt", {"threadId": self.thread, "turnId": turn})
