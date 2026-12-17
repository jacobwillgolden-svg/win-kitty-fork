# Guardrails for a shell that drives other coding agents

Status: draft, started 2026-12-17. The watch is now built into the pilot, tested and
installed in the skill folder, and since Jacob's "does it have to refuse prompts? can we
make the watches start automatically?" `send` starts it itself. The rules and signals are
cut down into `docs/ai-agents.md` (see "What was built", 2026-12-17 afternoon). Nothing is
committed yet; the questions in "To decide" are Jacob's.

kitty's remote control lets one coding agent (the parent shell) open others in
windows beside it, type to them and read their screens. On 2026-12-17 a piloted
agent used half of its 5-hour limit and left almost nothing behind. The parent did
not notice, because nothing it watched could have told it. This note records what
happened and proposes what the parent shell should have had.

## What happened

The parent (Claude Code) piloted Codex CLI 0.178.0 through `pilot.py`, a wrapper on
`kitten @`. The job was two or three paintings, then a render script. Figures are
from Codex's session log, times are local.

| Turn | Time | 5-hour limit | Model calls | Of these, waits | Result |
|---|---|---|---|---|---|
| 1 | 09:26 to 10:14 | 0 to 23% | 34 | 16 | one usable picture |
| 2 | 10:14 to 11:03 | 23 to 39% | 30 | 16 | nothing |
| 3 | 11:31 to 11:57 | 39 to 50% | 23 | 4 | nothing saved |

(The calls are counted from usage events, some of which repeat, so a few are counted
twice. The waits and percentages are not affected.)

- **The image tool was failing.** Of nine requests, three ended in
  `network error: error decoding response body`, two ran into an 8 minute limit set by
  the parent, and two were still hanging when the turn was stopped.
- **Waiting was not free.** The tool hands control back every two minutes, and the
  model answers by calling `wait` again. Each of those is a full model call that sends
  the whole conversation. 36 waits used about 22 of the 50 points.
- **The conversation only grew.** It went from 17,000 tokens a call to about 100,000,
  because every turn reused it. About 5 million tokens were sent in all, 98% of them
  cached, against under 18,000 written. Cached tokens still moved the limit.
- **The parent repeated the mistake.** After two turns lost to the image tool it asked
  for two more pictures, in the same conversation.
- **The last turn saved nothing.** Codex was still preparing when it was stopped, and
  had not written a first version of its script to disk.

A browser-based image model then made the two missing pictures, one at the first try and one
at the second, each in under two minutes.

Not known: whether that morning's Codex update caused the failures, and who or what
interrupted turn 3. The parent did not.

## Why the parent did not see it

1. **The screen looked healthy.** `pilot.py wait` treats "esc to interrupt" as work in
   progress. A hung tool shows exactly that, with the clock still running.
2. **`wait` reports once, at the end.** It is silent for up to 30 minutes.
3. **`idle` means several things.** A finished turn, a failed one and an interrupted one
   all end in a still screen.
4. **Nobody was reading the limit.** The log has it after every model call. The screen
   gave its first warning in turn 3, at about half.
5. **No budget was agreed.** The brief said what to make, not what it might cost or when
   to give up.

## Rules for the parent shell

Before sending work:

1. Give each job a cap in points of the limit, and tell the agent what it is.
2. Start a new conversation for a new job. Put what it needs in one short brief file.
3. Say what not to do: tools known to be broken, retries, sub-agents, the web.
4. Ask for a first working version on disk early, then improvements.
5. Start the watchdog before sending the prompt, never after.

While it runs:

6. Watch the session log, not only the screen. The screen shows questions, the log shows
   cost, errors and hangs.
7. Judge progress by files made, not by "Working".
8. After two failures of the same tool, stop using that tool for the day. Do the step
   another way, or ask the user.
9. Never let an agent sit in a wait loop. If a step is slow, run it outside the agent and
   prompt the agent when it is done.
10. Tell the user early when a job is going badly: what it has cost, what exists.

When it stops:

11. Find out which ending it was: done, interrupted, error, cap. Do not restart after an
    interruption you did not cause until the user agrees.
12. Report the cost with the result.

## The watchdog

A prototype ran for the first time on the next job that day (appendix). It follows the
newest session log, prints one line for each thing the parent would act on, and presses
escape in the agent's window when a hard limit is met.

| Signal | Source | Warn | Stop |
|---|---|---|---|
| 5-hour limit used | `token_count`, `rate_limits.primary.used_percent` | every 2 points | at the cap |
| Waits in a row | `function_call` named `wait` | 4 | 7 |
| Forbidden tool | name found in a call's arguments | | at once |
| No log activity | time since the last event | 7 minutes | |
| Files made | a list from the brief | each, once | |
| Turn over | `task_complete`, `turn_aborted`, errors | with the cost | |

First run, on the next job that day: the agent finished by itself in about 20 minutes, at
59% against a cap of 60%, so the stop was never tested. The job used 9 points (50 to 59%) and
left a script, 48 frames in two sizes, a film and a report. A call sent 16,000 tokens at the
start and 55,000 near the end. Not a fair comparison with the morning: the job was different
and used no image tool.

Known weak points:

- The log's format belongs to Codex and can change with any update. If no usage event
  comes in the first minutes, the watchdog should say so and not stay silent.
- A cap is checked between calls, so one long call can pass it.
- Percentages are for the whole account. Other Codex sessions move them too.
- If the watchdog itself dies, the agent runs on unwatched.
- It knows only Codex. Grok Build's log has not been looked at.

## Proposed changes

1. **In this repo: this document**, cut down to the rules and the signals, as
   `docs/ai-agents.md`. No change to kitty's C or Python code is needed: `send-key`,
   `get-text` and user variables were enough.
2. **In the pilot** (`pilot.py`; the live copy is in `~/.claude/skills/kitty-pilot/`, and
   its backup is this repo's `kitty-pilot/` on the private remote, since 6c6a1c2):
   - `watch NAME --cap 60 --expect FILE --forbid TOOL`: the watchdog as a command;
   - `send --cap N`, which refuses to send unless a watchdog is running;
   - `open` records the new window's session log, so nothing has to guess the newest;
   - `wait` answers `done`, `interrupted`, `error` or `capped` in place of `idle`, from
     the log.
3. **Perhaps: show it in kitty.** The watchdog could set a user variable on the agent's
   window, and the tab title or a dashboard panel could show "53% of 60%". The user then
   sees the cost without asking. Setting variables needs a password the pilot does not
   have today.

## What was built (2026-12-17 afternoon)

In the pilot, tested with kitty and Codex faked (47 tests, two of them starting a real
watch process, as `send` does; each of 35 checks, undone in a copy, fails them) and against the day's two
real logs, replayed at their own pace. Installed in `~/.claude/skills/kitty-pilot/` once
kitty was closed (Jacob: "win kitty is closed you may install").

- `watch NAME --cap POINTS [--stop-at PERCENT] [--expect FILE] [--forbid WORD]
  [--over-cap]`: the watchdog as a command, one per window. The cap is the points this
  job may use, counted from the limit's last reading before it; a cap over 50 is refused
  as a percentage given as points, and `--stop-at` is the percentage. It runs as a
  process of its own for the whole job, across turns, and ends at a stop, when its window
  closes, at `unwatch`, after 3 hours with nothing to watch, or once kitty has gone 5
  minutes without answering.
- `send` starts the watch when a prompt goes to a Codex window with none running (at
  first it refused the prompt; Jacob asked "does it have to refuse prompts? can we make
  the watches start automatically?"). `--cap`, `--stop-at`, `--expect` and `--forbid`
  on that `send` set it; a later `send` with new ones starts it again with them. A
  window's job is its whole life: a watch started again on it keeps its points (and, if
  the last one beat in the past half hour, counts what Codex spent in between) and its
  settings, and forbidden words are only ever added. Enter pressed in a Codex window
  (`key NAME enter`, after `send --no-enter`) does the same. A prompt is held back only
  after a stop at the cap until `watch --over-cap`, while a stop is still ending a turn,
  or when the watch can't start (it says why).
- `open` can't record the log: Codex writes a conversation's log when its first prompt
  is sent (made 12:01:56.856; Codex had started at 12:01:49). The first `send` finds it,
  by the window's folder and the prompt's time, and a later conversation (after `/new`)
  is found the same way.
- `wait` answers from the log: `done`, `interrupted`, `capped`, `stopped` (another of
  the watch's limits) or `error`; `asking` from the screen as before; and `warned` the
  moment the watch warns, so the parent hears within seconds, not at the end. Its first
  line carries the tally ("8 of 10 points, 31 calls").
- Signals beyond the prototype: Codex's message to its user mid-turn
  (`send_message_to_user_async`), half the cap, no reading of the limit in 3 minutes of
  work, no log a minute after a prompt, and an escape that doesn't end the turn (pressed
  once more at 20 s). Calls are counted from `token_usage_record`, one per call, so
  repeats no longer count twice.

Replayed, with kitty faked and nothing pressed:

- The morning's log with a cap of 10: stopped at 09:40:27, 14 calls in, where it went on
  to 50 points.
- With `--forbid image_gen__imagegen`, the name Codex's code calls the tool by: stopped
  at 09:27:58, at the first real image request. `--forbid imagegen` stopped it at
  09:26:33, for reading the tool's instructions.
- The waits rule never stopped it (never 7 in a row); it warned at 10:07, 10:34 and
  10:50. The watch would also have passed on Codex's 11:44 message: "Both one-shot
  painting requests timed out ... Neither produced a file."
- The second job with a cap of 10: done by itself, no warning.

Also found: the installed Codex CLI is 0.178.0, but every session log says 0.177.4. The
sessions run in Codex's app server (0.177.4, running since 08:40), which writes the logs.

Not done: Grok Build, which keeps `~/.grok/agent-host/sessions/<id>/usage.json` (tokens
and calls per turn) but no percentage of a limit, so what its cap would be is open; and
showing the tally in kitty (proposal 3).

## To decide

- Does the pilot move into this repo, or does the repo only document it? It is already
  backed up in `kitty-pilot/` on the private remote. Suggested: keep it so, live copy in
  the skill folder, never on `fork`.
- Default cap: a fixed 10 points a job, or chosen for each? Built: 10, unless the watch
  is given another.
- At the cap: stop at once, as now, or first ask the agent to save its work? Built: stop
  at once, as the prototype did.
- Should the parent need the user's word to go over a cap? Suggested: yes. Built so:
  `send` holds a window's prompts after a stop at its cap until `watch --over-cap`, which
  the manual says needs Jacob's word.
- This draft names one day's work. One of the remotes (`fork`) is public: cut "What
  happened" to a paragraph before it goes there. `docs/ai-agents.md` names no day's
  work, paths or people; this file does.

## Appendix: the prototype

Run from a shell inside kitty, with the cap and the time after which the log was created.
Paths and the window's name are fixed in it.

```python
"""Watch Codex's newest session log; report what matters, stop it at the cap. args: CAP START_EPOCH"""
import glob, json, os, subprocess, sys, time
cap, start = float(sys.argv[1]), float(sys.argv[2])
R = 'D:/radiant-renders/happiest-thought'
def say(*a): print(time.strftime('%H:%M'), *a, flush=True)
def stop(why):
    r = subprocess.run([sys.executable, 'C:/Users/jacob/.claude/skills/kitty-pilot/pilot.py', 'key', 'codex-1', 'escape'], capture_output=True, text=True)
    say('STOPPED CODEX:', why, '| escape exit', r.returncode, (r.stderr or '')[-200:])
f = None; t0 = time.time()
while f is None:
    c = [p for p in glob.glob('C:/Users/jacob/.codex/sessions/**/*.jsonl', recursive=True) if os.path.getctime(p) >= start]
    f = max(c, key=os.path.getctime) if c else None
    if f is None and time.time() - t0 > 180: say('no new session log after 3 minutes'); sys.exit(1)
    time.sleep(2)
say('watching', os.path.basename(f))
pos = calls = waits = 0; pct = None; told = None; quiet = time.time(); files = {}; stalled = False
while True:
    with open(f, encoding='utf-8', errors='replace') as h:
        h.seek(pos); data = h.read(); end = data.rfind('\n') + 1
        pos += len(data[:end].encode('utf-8', 'replace'))
    for l in data[:end].splitlines():
        try: p = json.loads(l).get('payload') or {}
        except Exception: continue
        if not isinstance(p, dict): continue
        quiet = time.time(); stalled = False; k = p.get('type')
        if k in ('function_call', 'custom_tool_call'):
            a = str(p.get('arguments') or p.get('input') or ''); waits = waits + 1 if p.get('name') == 'wait' else 0
            if 'image_gen' in a or 'imagegen' in a: stop('it reached for the image tool'); sys.exit(0)
            if waits == 4: say('WARNING: 4 waits in a row')
            if waits >= 7: stop('7 waits in a row'); sys.exit(0)
        elif k == 'token_count':
            calls += 1; pct = ((p.get('rate_limits') or {}).get('primary') or {}).get('used_percent', pct)
            last = ((p.get('info') or {}).get('last_token_usage') or {}).get('input_tokens')
            if pct is not None and (told is None or pct >= told + 2): say(f'5h limit {pct:.0f}%, {calls} calls, last sent {last} tokens'); told = pct
            if pct is not None and pct >= cap: stop(f'{pct:.0f}% reached'); sys.exit(0)
        elif k in ('task_complete', 'turn_aborted', 'error', 'stream_error'):
            say(k, f'at {pct}%, {calls} calls', str(p.get('message') or p.get('reason') or '')[:200])
            if k in ('task_complete', 'turn_aborted'): sys.exit(0)
    for p in [R + '/scripts/flipbook_lift.py', R + '/work/flipbook/out/drop.mp4', R + '/work/flipbook/out/sheet-drop.jpg', R + '/work/flipbook/out/REPORT.md']:
        if os.path.exists(p) and p not in files: files[p] = 1; say('made', p.split('thought/')[1])
    if time.time() - quiet > 420 and not stalled: say('WARNING: nothing in the log for 7 minutes'); stalled = True
    time.sleep(3)
```
