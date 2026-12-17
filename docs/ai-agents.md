# One coding agent driving others

kitty's remote control lets a coding agent in one window open others beside it, type to them, press their keys and
read their screens. `kitty-pilot/` in this repo does that for Claude Code driving Codex CLI and Grok Build, with a
remote-control password of its own that reaches only the windows it opened. No change to kitty's C or Python code was
needed: `launch`, `send-text`, `send-key`, `get-text` and user variables are enough.

This page is about the cost of it. A driven agent can spend a large share of its usage limit while its window looks
healthy, and the agent driving it sees only the window.

## Why the screen is not enough

A piloted Codex once used half of its 5-hour limit in a morning and left almost nothing behind. Its image tool kept
failing. Codex's own `wait` tool hands control back every two minutes, and the model answered each time by calling it
again: 36 of its model calls only waited, each one resending the whole conversation, which grew from 17,000 tokens a
call to about 100,000. Nearly all of it was cached, and cached tokens still count against the limit. Throughout, the
screen said "Working (esc to interrupt)", which is also what a hung tool shows.

Three things on the screen mislead:

- "esc to interrupt" means a turn is open, not that work is being done.
- A finished turn, a failed one and an interrupted one all end in a still screen.
- The limit is not on the screen until Codex warns about it, at about half.

Codex's session log (`~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl`) has all three. Replayed against that morning's
log, a cap of 10 points would have stopped the job after 14 minutes and 14 model calls, where it went on to 50 points.

## Rules for the agent that drives

Before sending work:

1. Give each job a cap in points of the limit, and tell the agent what it is.
2. Start a new conversation for a new job, with what it needs in one short brief file.
3. Say what not to do: tools known to be broken, retries, sub-agents, the web.
4. Ask for a first working version on disk early, then improvements.
5. Have the watch start with the first prompt, never after it. Here `send` starts it.

While it runs:

6. Watch the session log, not only the screen. The screen shows questions; the log shows cost, errors and hangs.
7. Judge progress by files made, not by "Working".
8. After two failures of the same tool, stop using that tool for the day. Do the step another way, or ask the user.
9. Never let an agent sit in a wait loop. If a step is slow, run it outside the agent and prompt the agent when it is
   done.
10. Tell the user early when a job is going badly: what it has cost, what exists.

When it stops:

11. Find out which ending it was: done, interrupted, error or cap. Do not start again after an interruption you did not
    cause until the user agrees, and do not go past a cap without the user's word.
12. Report the cost with the result.

## The watch

`pilot.py send` starts the watch when a prompt goes to a Codex window that has none running, with the cap given on
that send (10 points if none). The watch runs as a process of its own and follows the window's session log. It writes
a line for each thing the driving agent would act on, to a file that `pilot.py wait` reads, so `wait` returns early on
a warning and the driving agent hears within seconds. At a hard limit the watch presses escape in the agent's window.
A window's job is its whole life: a watch started again on it keeps the points already spent and its settings. `send`
holds a prompt back only after a stop at the cap, until the user allows more, or while a stop is still ending a turn.
The watch ends when its window closes, after 3 hours with nothing to watch, or once kitty has stopped answering.

| Signal | From the log | Said | Stops it |
|---|---|---|---|
| Points of the 5-hour limit | `token_count`, `rate_limits` (the 300-minute window), `used_percent` | every 2 points; at half the cap, a warning | at the cap |
| Model calls | `token_usage_record`, one per call | with each tally | |
| Codex's `wait` tool in a row | `function_call` named `wait` | at 4 | at 7 |
| A tool the job may not use | the word in a call's name or arguments | | at once |
| Nothing new in the log | time since the last line, while a turn is open | after 7 minutes | |
| No usage readings | an open turn at work with none | after 3 minutes | |
| A message to its user mid-turn | `send_message_to_user_async` | its text | |
| Files made | paths given to the watch | each, once | |
| Turn over | `task_complete`, `turn_aborted`, `error` | with what it cost | |

A forbidden tool is named the way the agent's calls name it. Codex calls its image tool as
`tools.image_gen__imagegen(...)` inside its code, so `image_gen__imagegen` stops the first real request. The looser
`imagegen` also matches Codex reading that tool's instructions, five seconds into the job.

The log's conversation is found by the folder Codex works in and the time of the prompt: Codex writes a conversation's
log when its first prompt is sent, not when it starts. What the pilot knows of each window, its log and its watch is
kept outside the repo, in the user's local application data.

## Known weak points

- The log's format belongs to Codex and can change with any update. If no usage reading comes in the first minutes of
  work, the watch says so rather than staying silent.
- A cap is checked between calls, so one long call can pass it.
- The percentage is the whole account's: other Codex sessions move it too.
- If the watch dies, a turn already running goes on unwatched until the next prompt starts a watch again. What was
  spent in between counts only if the gap was under half an hour.
- Only Codex's log is read. Grok Build keeps per-session usage (`usage.json`, tokens and calls per turn) but no
  percentage of a limit, so it has no watch yet.

## What others found

- **A budget the working agent is told about is not a limit.** Ramp Labs gave coding agents a live budget counter and
  a tool to ask for more. Across more than 14,000 messages the agents never mentioned the budget and never used the
  tool, and when made to decide, they approved their own spending 97% of the time. Their fix was to take the spending
  decision away from the agent doing the work ([Ramp Labs](https://labs.ramp.com/research/coding-agents-ignore-spend/)).
  Here the watch is outside Codex, and going past a cap is the user's decision, not the driving agent's.
- **Stopping conditions and checkpoints.** Anthropic's guide to agents: agents can "pause for human feedback at
  checkpoints or when encountering blockers", and "it's also common to include stopping conditions (such as a maximum
  number of iterations) to maintain control"
  ([Building effective agents](https://www.anthropic.com/engineering/building-effective-agents)). OpenAI's guide says
  to limit an agent's retries and actions and hand over to a person when it passes them, and before risky actions
  ([A practical guide to building agents](https://cdn.openai.com/business-guides-and-resources/a-practical-guide-to-building-agents.pdf)).
- **Loops: warn first, then stop.** Some agents look for the same tool call repeated in a short window, tell the model
  the first time, and stop it if it goes on
  ([koda's loop guard](https://docs.rs/crate/koda-core/0.2.9/source/src/loop_guard.rs)). The watch's rule for Codex's
  `wait` tool (a warning at 4 in a row, a stop at 7) is that rule for one tool.
- **The agents' own limits.** Claude's Agent SDK takes a maximum number of turns and a dollar budget for a run, both
  unset unless given ([the agent loop](https://code.claude.com/docs/en/agent-sdk/agent-loop)). Codex runs hooks it has
  been told to trust, and a hook before a tool call can refuse it ([Codex hooks](https://developers.openai.com/codex/hooks)):
  that could refuse a forbidden tool before it runs, where the watch presses escape after. Recent Codex versions also
  carry an experimental token budget per session (`rollout_budget` in its settings), which could back up a watch that
  dies. Neither is used here yet.
