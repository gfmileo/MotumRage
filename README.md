<img src="assets/icon.png" width="96" align="right" alt="">

# MotumRage

Type or say what you want done, and an AI model does it on your Windows computer, with the real mouse and keyboard, in any app.

![The bar: waiting for a task, working on one, asking before it pays, and finished](assets/bar.png)

> [!WARNING]
> It controls your real computer and works on its own: it clicks, types, sends and submits. It can make mistakes. Read [Staying in control](#staying-in-control) before the first task, and stay with it until you know how it behaves.

## Start

You need Windows 10 (version 2004) or 11, 64-bit, and one of the command lines [below](#models), signed in.

1. Download `MotumRage.zip` from the [latest release](https://github.com/gfmileo/MotumRage/releases/latest).
2. Unzip it into a folder of your own, such as Documents. Not into Program Files: it writes its settings beside itself.
3. Open `MotumRage.exe`.

Windows may say that it does not know the app, because the program is not signed. Choose **More info**, then **Run anyway**, or [run it from the source](CONTRIBUTING.md).

## Using it

- **The bar:** type and press Enter. Click the waves to talk instead (the microphone is off until you do). The up arrow brings your last 10 messages back, the down arrow goes forward again. Click the picture on the left to change the model or quit. Drag any part of the bar to move it anywhere, also to another monitor. It opens there the next time.
- **Its answers** can be selected and copied when it has finished: drag over them, or press Ctrl+A in them, then Ctrl+C. Long ones scroll.

### Staying in control

- **Stop it:** move the mouse, click, or press any key. It pauses at once, and goes on by itself when you leave both alone for 2 seconds. Esc keeps it paused: then press Continue, type what to change, or press Stop to give the task up. It also waits while you are in the bar.
- **It works on its own.** What you leave open it decides, and it sends, posts and submits when the task calls for it. To keep it from that, say so ("but don't send it").
- **It does not stop by itself** before the task is finished, so you can leave it alone for hours. After an error (no internet, plan used up) it tries again, at last every 5 minutes. Only its questions below wait for you: name what it may delete, and the terminal it may type into, and it does not ask. A long task uses your plan until it is finished or you press Esc.
- **It asks first** before it pays (each time), before it deletes, overwrites or uninstalls something you did not ask it to, and before it types into a terminal you did not name. One Yes to the last two counts for the whole task. This goes by the name the model gives the button, so it is a safety net, not a guarantee.

### What leaves your computer

- While it works on a task, pictures of the monitor it is looking at, your task and the titles of your open windows go to the company behind the model you chose, through its command line. Close what it should not see. The model does not see the bar in its pictures.
- Speech becomes text on your computer. The first time you use the microphone, it downloads the speech model (about 150 MB) from Hugging Face.
- `MotumRage.ini`, beside the program, holds the place of the bar and your last 10 messages as plain text. Delete it while the app is closed to forget both.
- `agy` saves every screenshot and task text it gets on your computer. The app deletes them when it closes, when you change the model, and at the next start with AGY after a crash.
- MotumRage itself collects nothing.

## Models

All run through their own command line and your login there. Install at least one:

| In the list | Command line | Sign in with |
|---|---|---|
| Claude Sonnet, Opus, Haiku | `claude` | `claude auth login` |
| AGY Helium | `agy` | `agy login` |
| Astra 6.3 | `codex` | `codex login` |

> [!NOTE]
> If `ANTHROPIC_API_KEY` is set on your computer, Claude Code uses that key instead of your plan, and each look at the screen is billed to it. Remove the variable to use your plan. API keys for `agy` and `codex` are ignored.

To add or change a model, edit `MODELS` in `brains.py`. The first entry is the default.

## From Claude Code, Codex and Antigravity

`/motumrage this so that we can continue` hands the step you are stuck on to the bar, waits, and goes on with the result. In Codex it is `$motumrage`.

Open `install-skill.bat` to install the skill for all three, or to update it. Do that again if you move the folder.

The skill runs `task.exe "what to do"`, which works from any script too. Such a task can send and submit, but it needs your Yes in the bar before it pays, deletes or types into a terminal, whatever its text says.

## How it works

| Thread | File | Does |
|---|---|---|
| Bar | `motum.py` | The bar (Qt) |
| Eyes | `win.py` | Grabs the screen from the GPU 20 times a second and keeps only the 3 newest frames |
| Agent | `agent.py` | Sends the newest frame to a CLI that stays running, and reads actions out of the reply while it is being written |
| Hands | `win.py` | Carries the actions out with `SendInput`. Before a click it checks that the spot still looks as it did in the model's picture |
| Watch | `win.py` | Hooks that notice your own mouse and keyboard, only while the agent is acting |
| Tasks from other programs | `task.py` | Hands a task to the bar through a named pipe that only your Windows user can open |
| Voice | `voice.py` | Speech detection and speech to text on this computer. Off until you click the waves |

A command line takes one picture per turn, not a video, so the model sees the screen about once a second.

## Contributing

Bug reports, ideas and pull requests are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) gets you from a clone to a running app with one double-click.

## License

[MIT](LICENSE). The download also contains other people's packages under their own licenses, listed in its `licenses` folder. Qt and PySide6 are used under the [LGPL 3](licenses/LGPL-3.0.txt): their source is at [code.qt.io](https://code.qt.io/), and you may replace their files in the `_internal` folder with your own build.

MotumRage is not made or endorsed by Anthropic, Google or OpenAI.
