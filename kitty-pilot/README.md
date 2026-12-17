# kitty-pilot

Claude Code in kitty's parent shell drives Grok Build and Codex CLI in kitty windows of their own, side by side. It
opens them, types a prompt and presses Enter, waits for them to finish, reads their screens, and answers Codex's
approval prompts. Built 2026-12-15 for this kitty on Windows. Since 2026-12-17 a watch holds each Codex job to a cap
on Codex's 5-hour limit and stops it there (`docs/ai-agents.md` has why, the rules and the signals).

## The parts

| In this folder | Installed as |
|---|---|
| `claude-skill/SKILL.md`, `claude-skill/pilot.py` | `~/.claude/skills/kitty-pilot/`: the skill Claude Code loads, and the script it runs |
| `kitty/pilot-rc-check.py` | `~/.config/kitty/pilot-rc-check.py`: what the pilot's password may reach |
| `kitty/pilot-rc.conf.example` | `~/.config/kitty/pilot-rc.conf`, with a password of its own |
| `tests/test_pilot.py` | nothing: run it here, `python tests/test_pilot.py` (kitty and Codex faked) |

The password is never in this repo: the real `pilot-rc.conf` and `pilot-rc.pw` stay on the PC, and `.gitignore` here
refuses both.

## Install

1. Copy `claude-skill/` to `~/.claude/skills/kitty-pilot/`, and `kitty/pilot-rc-check.py` to `~/.config/kitty/`.
2. From this folder, make the password and both files that hold it (nothing is printed):

   ```
   python -c "import secrets, pathlib; k = pathlib.Path.home() / '.config/kitty'; pw = secrets.token_urlsafe(24); (k / 'pilot-rc.pw').write_text(pw); (k / 'pilot-rc.conf').write_text(pathlib.Path('kitty/pilot-rc.conf.example').read_text().replace('REPLACE_WITH_THE_PASSWORD_IN_pilot-rc.pw', pw))"
   ```

3. kitty must listen and take passwords (`listen_on tcp:127.0.0.1:0` and `allow_remote_control password` in
   kitty.conf or a file it includes). Add `include pilot-rc.conf` to kitty.conf, after any other remote-control
   password, then reload kitty's config (ctrl+shift+F5) or restart kitty.
4. Start Claude Code in a kitty window: kitty gives it `KITTY_LISTEN_ON` and `KITTY_PUBLIC_KEY`, which the pilot needs.

## What the password can reach

`pilot-rc-check.py` runs inside kitty for every request made with the pilot's password. It lets through only:

- opening a window or tab whose command is exactly `powershell -NoLogo -NoExit -Command grok|codex.cmd [plain
  arguments]`, with no remote control, watcher, password, environment or input of its own;
- typing into, reading, listing and closing the windows kitty started with that command.

A window counts as the pilot's by the command kitty started it with, which nothing running inside it can change. Your
own shells, and the Claude that pilots, can never be typed into, read or closed with this password, and a refused
request types nothing.

## Using it

`claude-skill/SKILL.md` is the manual, and Claude loads it when asked to have Grok or Codex do something.

## The watch

A Codex job is watched from its first prompt. `pilot.py send` starts the window's watch, a process of its own, when
none runs (`--cap`, `--stop-at`, `--expect` and `--forbid` on that send set it, with a cap of 10 points if none is
given), and `pilot.py watch` starts one by hand. It follows the window's session log in `~/.codex/sessions`, says what
the parent would act on (the cost every 2 points, half the cap, Codex's wait tool 4 times in a row, nothing new in the
log for 7 minutes, Codex telling its user something mid-turn, the files the job makes, each turn's end with its cost),
and presses escape at the cap, at 7 waits in a row, or when a call holds a word the job may not use (`--forbid`). It
ends when its window closes, after 3 hours with nothing to watch, or once kitty has gone 5 minutes without answering.
A window's job is its whole life: a watch started again on it keeps its points and settings. `send` (and Enter in a
Codex window) holds a prompt back only after a stop at the cap, until `watch --over-cap`; while a stop is still ending
a turn; or when the watch can't start, saying why. `wait` returns `warned` the moment the watch warns, and otherwise
how the turn ended, from the log: `done`, `interrupted`, `capped`, `stopped` or `error`.

What the pilot knows of each window (its folder, its log, its watch) is kept in `%LOCALAPPDATA%\kitty-pilot`, never
in this repo. Grok Build has no watch yet.

Tried 2026-12-15 in a test kitty:

- Both agents were opened and prompted in parallel, and both answered. Requests aimed at other windows were refused.
- Codex's approval prompts: `wait` reports `asking` within seconds, `y` approves once, and Escape declines. For an
  edit, the change itself is shown above its prompt.
