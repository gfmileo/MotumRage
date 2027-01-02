<img src="assets/icon.png" width="96" align="right" alt="">

# MotumRege

The name is Latin: *motum* is "movement" and *rege* is "control", so *motum rege* means "control movement".

Type or say what you want done, and an AI model does it on your Windows computer, with the real mouse and keyboard, in any app.

![The bar: waiting for a task with two files attached, working on one, asking before it pays, and finished](assets/bar.png)

> [!WARNING]
> It controls your real computer and works on its own: it clicks, types, sends and submits. It can make mistakes. Read [Staying in control](#staying-in-control) before the first task, and stay with it until you know how it behaves.

## Set up

MotumRege has no AI of its own. It uses **one** of these three programs on your computer, with your own account:

[Claude](#with-claude) · [Codex](#with-codex) · [Antigravity](#with-antigravity)

So **install one and sign in first**, then open MotumRege. The chat website or the desktop app alone is not enough. You also need Windows 10 (version 2004) or 11, 64-bit.

### Does a free account work?

| Program | Free account |
|---|---|
| Antigravity | **Yes.** A free personal Google account includes the command line and the model MotumRege uses, with a weekly limit ([plans](https://antigravity.google/docs/plans)) |
| Codex | **Not certain.** Free ChatGPT accounts include Codex ([help page](https://help.openai.com/en/articles/11369540)), but we found nothing that says they get Astra 6.3, the model MotumRege uses. It may be refused |
| Claude | **No.** The free plan does not include Claude Code. You need a paid plan, or a Console account that is billed by use ([requirements](https://code.claude.com/docs/en/setup)) |

This is what the companies' pages said on 28 December 2026. Every look at the screen counts towards your limit, about one a second while it works, so a long task can use up a free one.

### Step 1: install one of them and sign in

Open PowerShell: press the Windows key, type `powershell`, press Enter. Then follow the part for yours.

#### With Claude

1. Install Claude Code ([other ways](https://code.claude.com/docs/en/setup)):
   ```powershell
   winget install Anthropic.ClaudeCode
   ```
2. Close PowerShell and open it again, so that it finds the new program.
3. Sign in. Your browser opens:
   ```powershell
   claude auth login
   ```
4. Check that it worked. It should show `"loggedIn": true`:
   ```powershell
   claude auth status
   ```

#### With Codex

1. Install the Codex command line ([other ways](https://github.com/openai/codex#quickstart)):
   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://chatgpt.com/codex/install.ps1 | iex"
   ```
2. Close PowerShell and open it again, so that it finds the new program.
3. Sign in. Your browser opens:
   ```powershell
   codex login
   ```
4. Check that it worked. It should say `Logged in`:
   ```powershell
   codex login status
   ```

#### With Antigravity

1. Install the Antigravity command line. The Antigravity desktop app alone is not enough:
   ```powershell
   winget install Google.AntigravityCLI
   ```
2. Close PowerShell and open it again, so that it finds the new program.
3. Sign in. Your browser opens:
   ```powershell
   agy login
   ```
4. Check that it worked. It should say `Signed in as` and your address:
   ```powershell
   agy login --status
   ```

### Step 2: open MotumRege

1. Download `MotumRege.zip` from the [latest release](https://github.com/gfmileo/MotumRege/releases/latest).
2. Unzip it into a folder of your own, such as Documents. Not into Program Files: it writes its settings beside itself.
3. Open `MotumRege.exe`. Windows may say that it does not know the app, because the program is not signed. Choose **More info**, then **Run anyway**, or [run it from the source](CONTRIBUTING.md).

### Step 3: choose your model

Click the picture on the left of the bar and pick one. It remembers your choice.

| You installed | Pick |
|---|---|
| Claude | **Claude Sonnet low** (already chosen), **Claude Opus low**, **Claude Fable 5.2 low** or **Claude Haiku** |
| Codex | **Astra 6.3 low** |
| Antigravity | **AGY Helium low** |

Until you pick, the bar says that Claude Code is not installed if you use one of the others.

### Step 4: try it

Type `open Notepad and write hello` and press Enter. Then take your hands off the mouse and keyboard: touching them pauses it. Esc keeps it paused.

### Step 5, if you like: use it from inside Claude Code, Codex or Antigravity

When one of them is stuck on something only a person at the screen could do, it can hand that step to MotumRege and go on with the result.

1. Open `install-skill.bat` in the MotumRege folder. It installs the skill for all three. Do this again if you move the folder.
2. Start a new session in your program.
3. Type the line for yours:

   | In | Type |
   |---|---|
   | Claude Code | `/motumrege open Notepad and write hello` |
   | Codex | `$motumrege open Notepad and write hello` |
   | Antigravity | `/motumrege open Notepad and write hello` |

4. If it asks whether it may run `task.exe`, allow it.

In the middle of other work, `/motumrege this so that we can continue` is enough: it works out the step from your conversation.

### If it does not work

| The bar says | Do this |
|---|---|
| `… is not installed` | Pick the model of the program you installed (step 3). If you did, quit MotumRege and open it again: it only finds programs that were there when it started |
| `… is not signed in` | Open PowerShell, run the command that the bar shows, and finish in your browser. Then press Continue, or give it the task |
| `… refuses this model` | Your account may not use it, or not on your plan. Pick another model (step 3) |
| `Trying again in … s` | The rest of the line says why: often no internet, or your plan is used up for now. It goes on by itself |

## Using it

- **The bar:** type and press Enter. Click the waves to talk instead (the microphone is off until you do). The up arrow brings your last 10 messages back, the down arrow goes forward again. Click the picture on the left to change the model or quit. Drag any part of the bar to move it anywhere, also to another monitor. It opens there the next time.
- **Files:** click the paper clip to choose files, paste them with Ctrl+V (also a screenshot or a copied picture), or drop them on the bar. Up to 5 go with your next message. Click one to take it off again. The model sees the pictures, reads the beginning of the texts, and gets the path of every file, so that it can open or upload it: "post this picture on my site", "fill the form in with what is in this file".
- **Its answers** can be selected and copied when it has finished: drag over them, or press Ctrl+A in them, then Ctrl+C. Long ones scroll.
- **New versions:** when a newer release is out, the bar says so. Click the picture on the left and choose **Update to …**. It downloads the release (about 140 MB), closes, and opens again as the new version. Your settings stay, and a task that runs is finished first.

### Staying in control

- **Stop it:** move the mouse, click, or press any key. It pauses at once, and goes on by itself when you leave both alone for 2 seconds. Esc keeps it paused: then press Continue, type what to change, or press Stop to give the task up. It also waits while you are in the bar.
- **It works on its own.** What you leave open it decides, and it sends, posts and submits when the task calls for it. To keep it from that, say so ("but don't send it").
- **It does not stop by itself** before the task is finished, so you can leave it alone for hours. After an error (no internet, plan used up) it tries again, at last every 5 minutes. Only its questions below wait for you: name what it may delete, and the terminal it may type into, and it does not ask. A long task uses your plan until it is finished or you press Esc.
- **For a whole night,** say how long and what to note: "check the inbox every 15 minutes until 7 and note every mail from Ana". Every look tells it the time, so it goes round again until then and not only once. What it notes stays with it for the whole task (the newest 20,000 characters), so the summary at the end holds what it found hours before. While it works, Windows does not sleep, turn the screen off or start the screen saver. Leave the monitor it works on switched on, dimmed if you like, and do not lock the PC: behind the lock screen it can do nothing.
- **It asks first** before it pays (each time), before it deletes, overwrites or uninstalls something you did not ask it to, and before it types into a terminal you did not name. One Yes to the last two counts for the whole task. This goes by the name the model gives the button, so it is a safety net, not a guarantee.

### What leaves your computer

- While it works on a task, pictures of the monitor it is looking at, your task and the titles of your open windows go to the company behind the model you chose, through its command line. Close what it should not see. The model does not see the bar in its pictures.
- What you attach goes there too: the path of every file, the pictures, and the first 8000 characters of the texts. Of any other file, such as a PDF, only the path goes, unless the model opens it on the screen.
- A picture you paste is saved as a file in your temp folder (`%TEMP%\MotumRege`), so that the model can upload it. Every start of the app uses the same names again.
- Speech becomes text on your computer. The first time you use the microphone, it downloads the speech model (about 150 MB) from Hugging Face.
- `MotumRege.ini`, beside the program, holds the place of the bar, the model you chose and your last 10 messages as plain text. Delete it while the app is closed to forget them.
- `MotumRege.log`, beside the program, holds the app's errors with their time, and no screenshots. Read it when the app stopped or went quiet. You can delete it at any time.
- `agy` saves every screenshot and task text it gets on your computer. The app deletes them when it closes, when you change the model, and at the next start with AGY after a crash.
- When it opens, and once a day while it stays open, the app you downloaded asks GitHub for the number of the newest release. It sends nothing about you or your computer, but GitHub sees your IP address, as every website does. A new version is downloaded from GitHub only when you choose it.
- MotumRege itself collects nothing.

## Models

| In the list | Command line |
|---|---|
| Claude Sonnet, Opus, Fable 5.2, Haiku | `claude` |
| Astra 6.3 | `codex` |
| AGY Helium | `agy` |

> [!NOTE]
> If `ANTHROPIC_API_KEY` is set on your computer, Claude Code uses that key instead of your plan, and each look at the screen is billed to it. Remove the variable to use your plan. API keys for `agy` and `codex` are ignored.

To add or change a model, edit `MODELS` in `brains.py`. The first entry is the default.

## From your own scripts

`task.exe "what to do"` hands a task to the bar, prints how it goes and ends with 0 when it is done. The skill of [step 5](#step-5-if-you-like-use-it-from-inside-claude-code-codex-or-antigravity) uses it too. Such a task can send and submit, but it needs your Yes in the bar before it pays, deletes or types into a terminal, whatever its text says.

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
| New versions | `update.py` | Asks GitHub for the newest release, and puts it in the app's place when you choose it |

A command line takes one picture per turn, not a video, so the model sees the screen about once a second.

A monitor that is switched off or plugged in while the app runs is noticed: the monitors are counted again and the model keeps looking at the one it was on.

## Contributing

Bug reports, ideas and pull requests are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) gets you from a clone to a running app with one double-click.

## License

[MIT](LICENSE). The download also contains other people's packages under their own licenses, listed in its `licenses` folder. Qt and PySide6 are used under the [LGPL 3](licenses/LGPL-3.0.txt): their source is at [code.qt.io](https://code.qt.io/), and you may replace their files in the `_internal` folder with your own build.

MotumRege is not made or endorsed by Anthropic, Google or OpenAI.
