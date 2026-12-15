# kitty-pilot

Claude Code in kitty's parent shell drives Grok Build and Codex CLI in kitty windows of their own, side by side. It
opens them, types a prompt and presses Enter, waits for them to finish, reads their screens, and answers Codex's
approval prompts. Built 2026-12-15 for this kitty on Windows.

## The parts

| In this folder | Installed as |
|---|---|
| `claude-skill/SKILL.md`, `claude-skill/pilot.py` | `~/.claude/skills/kitty-pilot/`: the skill Claude Code loads, and the script it runs |
| `kitty/pilot-rc-check.py` | `~/.config/kitty/pilot-rc-check.py`: what the pilot's password may reach |
| `kitty/pilot-rc.conf.example` | `~/.config/kitty/pilot-rc.conf`, with a password of its own |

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

Tried 2026-12-15 in a test kitty:

- Both agents were opened and prompted in parallel, and both answered. Requests aimed at other windows were refused.
- Codex's approval prompts: `wait` reports `asking` within seconds, `y` approves once, and Escape declines. For an
  edit, the change itself is shown above its prompt.
