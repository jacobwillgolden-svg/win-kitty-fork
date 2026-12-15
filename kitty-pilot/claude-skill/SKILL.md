---
name: kitty-pilot
description: Drive Grok Build and Codex CLI sessions in other win-kitty windows from this Claude session — open them, type prompts and press Enter, answer their questions, watch for their replies, read their screens. Use when Jacob asks to have Grok, Grok Build or Codex do something, to run them in parallel with this session, to "pilot", "prompt" or "check on" the Grok or Codex shells, or to hand work to them and bring their answers back.
---

# kitty-pilot

Claude in kitty's parent shell drives Grok Build (`grok`) and Codex (`codex`) in their own kitty windows, side by side,
through `pilot.py` beside this file. Jacob watches them work in those windows. Built 2026-12-15.

Run every command from this session's shell (it must be inside kitty: it needs `KITTY_LISTEN_ON` and
`KITTY_PUBLIC_KEY`, which kitty sets):

```
P="python C:/Users/jacob/.claude/skills/kitty-pilot/pilot.py"
$P open grok                 # a new window beside this one, in this working directory: prints its name, grok-1
$P open codex --cwd C:/path  # codex-1; --tab or --os-window for elsewhere; `-- ARGS` (last) passes plain arguments on
$P ls                        # the pilot's windows: name, id, title, cwd
$P send grok-1 "prompt"      # typed as a paste, then Enter. --file F for a long one, --no-enter to leave it typed
$P key codex-1 y             # keys: enter, escape, ctrl+c, up, down, tab, shift+tab, y, n, 1, 2 ...
$P read codex-1 --lines 40   # the screen now (--all: the scrollback too)
$P wait grok-1               # till it has finished (screen still 8 s, no "esc to interrupt") or asks: prints the screen
$P close codex-1
```

## How to work with them

- **In parallel:** send to each, then wait on each in the background, so you're told as each finishes:
  run `$P wait grok-1 --lines 80` and `$P wait codex-1 --lines 80` with Bash `run_in_background: true`. Do your own
  work meanwhile. `wait` returns `[name: idle]`, `[name: asking]` (a question waits for its answer, see below),
  `[name: matched]` (with `--until REGEX`) or `[name: timeout]` (default 1800 s), then the screen.
- **After `wait` says idle, read the screen before you trust it.** Idle can mean it finished, or that it asked
  something in its own words. Grok Build's first run in a folder asks "Do you trust the contents of this directory?":
  `key grok-1 y`.

## Codex's approval prompts

Codex has no mode that decides for itself what is safe to run, so it stops and asks before a command its sandbox
doesn't allow, or before an edit it isn't allowed to make. You answer for Jacob (tried 2026-12-15 on a test kitty:
command and edit prompts read, a yes ran once, a no stopped it). `wait` returns `[codex-1: asking]` within a few
seconds, the prompt on screen:

```
  Would you like to run the following command?        (or: Would you like to make the following edits?)
  Reason: Allow appending WORLD on a second line in hello.txt? The sandbox is read-only.
  $ Add-Content -LiteralPath .\hello.txt -Value "`r`nWORLD" ...        (an edit: its diff above, and Destination:)
› 1. Yes, proceed (y)
  2. Yes, and don't ask again for these files (a)       (commands: "... that start with `...`" (p))
  3. No, and tell Codex what to do differently (esc)
  Press enter to confirm or esc to cancel
```

- **Read all of it before answering:** the whole command, or the whole diff (`read codex-1 --lines 80`, `--all` for
  a long one). Judge it as your own command: yes only if it's what Jacob's task needs, in that task's folder.
- **Yes, this once:** `key codex-1 y`, then `wait` again. **No:** `key codex-1 escape` (Codex ends its turn), then
  `send` it what to do instead, or tell Jacob.
- **Bring to Jacob first** what you wouldn't do yourself without asking him: deleting or overwriting outside the
  task, git push, sending or posting anything, installing, network to unknown places, anything with keys or
  passwords. Say what Codex wants to run and why, and leave the prompt waiting.
- **Never pick "don't ask again"** (`a` or `p`) unless Jacob says so: it approves later commands nobody reads.
- After a no, Codex may still draw "▸ Ran ..." under "✗ You canceled the request to run ...": the cancel is what
  happened.
- **Long prompts:** write the prompt to a file and `send NAME --file PATH`. Line breaks are kept (Grok Build joins
  lines, so a space is put before each). Don't put secrets in prompts.
- **What it answered:** `read --lines N` shows only what's on screen. Codex keeps its earlier output in the scrollback
  (`read --all --lines 200`); Grok Build redraws its whole screen, so scroll its history with keys, or ask it to write
  its answer to a file you then read.
- **Stopping one:** `key NAME escape` interrupts a turn (Codex says "esc to interrupt"; check Grok Build's screen for
  its own hint); `key NAME ctrl+c` clears a typed prompt (tried in both); `close` ends the window and everything in it.
- Codex shows "Hook failed: hook returned invalid stop hook JSON output" after each turn here. Ignore it: the stop
  hook does run (Jacob's Claude stop-hook code works for Codex too; Codex only dislikes what it prints back), and Grok
  Build has its own. Never report it as a problem or try to fix it.
- They are separate agents with their own permissions (Grok Build runs "always-approve" here). Whatever you ask them
  to do, they do as Jacob: send them only what he wants done, and say in your reply what you had them do.

## What it can and can't reach

The pilot has its own kitty remote-control password (`~/.config/kitty/pilot-rc.pw`, set up in `pilot-rc.conf`), and
kitty checks every request made with it (`pilot-rc-check.py`). It can open only `powershell -NoLogo -NoExit -Command
grok|codex.cmd [plain args]` windows, and reach (type, read, close, list) only windows started that way. Jacob's other
shells and this one are out of its reach: kitty refuses, and a refused send-text types nothing. Windows opened by hand
can't be piloted: open them with `$P open`.

If a command says `KITTY_PUBLIC_KEY`/`KITTY_LISTEN_ON` is missing, this session isn't running in kitty. If kitty
refuses the pilot password, kitty was started before `include pilot-rc.conf` was added to kitty.conf: reload its
config (ctrl+shift+F5) or restart kitty.
