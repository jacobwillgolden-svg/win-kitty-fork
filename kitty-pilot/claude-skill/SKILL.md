---
name: kitty-pilot
description: Drive Grok Build and Codex CLI sessions in other win-kitty windows from this Claude session — open them, type prompts and press Enter, answer their questions, watch for their replies, read their screens — and hold each Codex job to a cap on Codex's 5-hour limit, with a watch that stops it there. Use when Jacob asks to have Grok, Grok Build or Codex do something, to run them in parallel with this session, to "pilot", "prompt" or "check on" the Grok or Codex shells, or to hand work to them and bring their answers back.
---

# kitty-pilot

Claude in kitty's parent shell drives Grok Build (`grok`) and Codex (`codex`) in their own kitty windows, side by side,
through `pilot.py` beside this file. Jacob watches them work in those windows. Built 2026-12-15; the watch 2026-12-17.

Run every command from this session's shell (it must be inside kitty: it needs `KITTY_LISTEN_ON` and
`KITTY_PUBLIC_KEY`, which kitty sets):

```
P="python C:/Users/jacob/.claude/skills/kitty-pilot/pilot.py"
$P open grok                 # a new window in mc-rice's grid (as ctrl+shift+enter), in this working directory: grok-1
$P open codex --cwd C:/path  # codex-1; --tab or --os-window for elsewhere; `-- ARGS` (last) passes plain arguments on
$P ls                        # the pilot's windows: name, id, title, cwd, and a Codex window's watch
$P send grok-1 "prompt"      # typed as a paste, then Enter. --file F for a long one, --no-enter to leave it typed
$P send codex-1 --file brief.md --cap 10   # to Codex: starts the window's watch first if none runs (see below)
$P key codex-1 y             # keys: enter, escape, ctrl+c, up, down, tab, shift+tab, y, n, 1, 2 ...
$P read codex-1 --lines 40   # the screen now (--all: the scrollback too)
$P wait codex-1              # till the turn ends, it asks, or its watch warns: how, the watch's lines, then the screen
$P watch codex-1 --cap 10    # a watch by hand, rarely needed: send starts one. It runs on by itself
$P unwatch codex-1           # its watch ends, with the tally (closing the window ends it too)
$P close codex-1
```

## A Codex job: the watch, every time

On 2026-12-17 a piloted Codex spent half of the 5-hour limit in a morning and left almost nothing. Its image tool kept
failing, 36 of its model calls only waited on it, every call resent a conversation grown to 100,000 tokens, and its
screen said "Working" throughout. Replayed through the watch, a cap of 10 points would have stopped it at 09:40, 14
calls in; that day's next job finished by itself at 8. The watch reads Codex's session log, which shows what its
screen can't: the 5-hour limit after every call, each tool it calls, and how each turn ended.

The watch starts by itself: `send` starts it when a prompt goes to a Codex window that has none running (since
Jacob's "does it have to refuse prompts? can we make the watches start automatically?", 2026-12-17), and its first
line says so (`watch: watching, cap 10 points: the 5-hour limit is at 50% now, so it stops by 60%`). It runs as a
process of its own and ends when the window closes, after 3 hours with nothing to watch, or when kitty is gone. A
window's job is its whole life: a watch started again on it (the next prompt after one ended) keeps its points and
settings. `send` holds a prompt back only after a stop at the cap, while a stop is still ending a turn (`wait` first),
or if the watch can't start (it says why).

Before sending:

1. **Give the job a cap** in points of the 5-hour limit it may use (`--cap` on its first `send`): 10 if none is given,
   unless Jacob says otherwise. A cap is points spent by this job, never the limit's percentage: to stop when the whole
   limit reaches 70%, `--stop-at 70` (with both, the sooner stops it; a cap above 50 is refused as a percentage). Tell
   Codex its cap in its brief.
2. **A new job gets a new window** (`open codex`), never an old conversation: every call resends all of it.
3. **One short brief file**, sent with `send --file`. Say what not to do: tools known to be broken, retries,
   sub-agents, the web.
4. **Ask for a first working version on disk early**, then improvements.
5. **Give the watch its settings on the first prompt:** `$P send codex-1 --file brief.md --cap 10 --expect
   out/drop.mp4 --forbid image_gen__imagegen`. `--expect` names files the job makes (from its folder); `--forbid` stops
   the job the moment a call holds that word: use the name Codex calls the tool by (`image_gen__imagegen`, as its log
   shows), not a looser word (`imagegen` also matches Codex reading that tool's instructions). A later `send` with new
   settings starts the watch again with them, its points kept; words forbidden and files expected are only ever added.
   Never raise a job's cap yourself: that's Jacob's.

While it runs:

6. **Keep a `wait` running** in the background. It returns when the turn ends, when Codex asks (`asking`), and when
   the watch warns (`warned`): half the cap spent, 4 of Codex's waits in a row (7 stop it), nothing new in its log for
   7 minutes (a hung tool still shows "esc to interrupt"), no reading of the limit (Codex's log may have changed), or
   Codex telling its user something mid-turn ("Codex says: ..."): you are that user. Read the lines, act, `wait` again.
7. **Judge progress by the files made** (the watch says "made X" for each `--expect`), never by "Working".
8. **After two failures of the same tool, stop using it for the day**: do the step another way, or ask Jacob; forbid it
   in the next job.
9. **Never leave an agent in a wait loop.** Run a slow step outside the agent, and prompt it when it's done.
10. **Tell Jacob early when a job is going badly**: what it has cost, what exists.

When it stops, `wait`'s first line says how, with the tally (`[codex-1: done, 8 of 10 points, 31 calls]`):

- `done`: it finished; read its screen.
- `interrupted`: escape pressed by someone else, you or Jacob. **Don't start a new turn after an interruption you
  didn't cause until Jacob agrees.**
- `capped`: the watch stopped it at its cap, and `send` (and Enter) hold that window's prompts from then on. **Going
  past a cap is Jacob's word only**; then `watch codex-1 --over-cap --cap N` for the points he allows from then on.
- `stopped`: the watch stopped it at another limit (7 waits in a row, a forbidden tool), its line says which.
- `error`: Codex's own error; read its screen.

11. **Report the cost with the result.**
12. **Close the window when the job is over** (`close`): its watch ends with it. `unwatch` ends only the watch.

The watch's limits: the percentage is the whole account's, so other Codex sessions move it too; the cap is checked
between calls, so one long call can pass it; and it reads only Codex's log. **Grok Build has no watch yet**: give it a
time limit and watch its screen. If a watch dies, the next prompt starts it again (within 20 s of its last sign of
life it's still taken for running), and what Codex spent meanwhile counts if that was under half an hour.

## How to work with them

- **In parallel:** send to each, then wait on each in the background, so you're told as each finishes:
  run `$P wait grok-1 --lines 80` and `$P wait codex-1 --lines 80` with Bash `run_in_background: true`. Do your own
  work meanwhile. `wait` returns how the turn ended (Codex, from its log: `done`, `interrupted`, `capped`, `stopped`,
  `error`), `asking` (a question waits for its answer, see below), `warned` (the watch said something to act on),
  `matched` (with `--until REGEX`), `idle` (Grok Build: its screen stood still) or `timeout` (default 1800 s).
- **After `idle` or `done`, read the screen before you trust it.** It may have finished, or asked something in its own
  words. Grok Build's first run in a folder asks "Do you trust the contents of this directory?": `key grok-1 y`.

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
grok|codex.cmd [plain args]` windows, and reach (type, read, press keys in, close, list) only windows started that way.
Jacob's other shells and this one are out of its reach: kitty refuses, and a refused send-text types nothing. Windows
opened by hand can't be piloted: open them with `$P open`. What the pilot knows of its windows (their folders, Codex
logs and watches) is in `%LOCALAPPDATA%\kitty-pilot`.

If a command says `KITTY_PUBLIC_KEY`/`KITTY_LISTEN_ON` is missing, this session isn't running in kitty. If kitty
refuses the pilot password, kitty was started before `include pilot-rc.conf` was added to kitty.conf: reload its
config (ctrl+shift+F5) or restart kitty.
