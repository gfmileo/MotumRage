# Contributing

Thank you for helping. Small pull requests are the easiest to review: one fix or one idea each. For something large, open an issue first, so that nobody works for nothing.

## Run it from the source

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/).
2. Clone the repository and open `MotumRege.bat`. The first time, it installs the packages into `.venv` and builds a small `MotumRege.exe` there, which runs `motum.py` under the app's own name and icon.

Close the bar and open `MotumRege.bat` again to see a change. To see errors in the terminal, run `.venv\Scripts\python motum.py` instead.

From the source, `task.exe` is `.venv\Scripts\python task.py "what to do"`.

## Test

```
.venv\Scripts\python test_motum.py
```

It takes a few seconds, moves no mouse and calls no model. GitHub runs it for every pull request, and checks that the packaged app still starts.

A new rule or a fixed bug should come with a test in `test_motum.py`. What only shows on a real screen (clicks, monitors, a new model) try by hand, and say in the pull request what you tried.

## Where things are

[How it works](README.md#how-it-works) in the README says what each file does. Common changes:

| To | Edit |
|---|---|
| Add or change a model | `MODELS` in `brains.py`. A new command line needs a class like `Claude` there, and its name and sign-in command in `PROGRAMS` |
| Change what the model is told | `SYSTEM` in `agent.py` |
| Change what needs the owner's Yes | `RISKY` and `risk` in `agent.py` |
| Add an action | `check` and `Hands._do` in `win.py`, and its line in `SYSTEM` |
| Change the look | the drawing part of `motum.py` |

Keep these as they are, or explain why not:

- The model gets no tools of its own. It can only write the actions that `check` allows.
- Paying, deleting and typing into a terminal need the owner's Yes, in code and not only in the prompt.
- The owner's mouse and keyboard always win.

## Before you post

Screenshots, `MotumRege.ini` and logs can show private things. Look through them first. Report a security problem [privately](https://github.com/gfmileo/MotumRege/security/advisories/new), not in an issue.

## Package and release

```
uv pip install pyinstaller==6.22.3
.venv\Scripts\pyinstaller --noconfirm MotumRege.spec
```

This writes `dist\MotumRege.zip`. To release, a maintainer pushes a tag such as `v1.0.1`: GitHub tests, packages and publishes it. The apps people have look for exactly that: a tag of the form `v1.2.3`, with a `MotumRege.zip` in its release (`update.py`).

By contributing you agree that your work is under the [MIT license](LICENSE).
