"""kitty-pilot: the Claude in kitty's parent shell drives Grok Build and Codex in kitty windows of their own (2026-12-15),
and a watch holds each Codex job to what it may cost (2026-12-17).

    python pilot.py open grok|codex [--name NAME] [--cwd DIR] [--tab|--os-window] [-- AGENT ARGS...]
    python pilot.py ls
    python pilot.py send NAME "prompt"        types it (as a paste) and presses Enter; or --file F, or - for stdin;
                                             --no-enter to leave it typed. A prompt to Codex starts the window's
                                             watch if none runs: [--cap POINTS] [--stop-at PERCENT] [--expect FILE]...
                                             [--forbid WORD]... set it (a cap of 10 points if none is given)
    python pilot.py watch NAME [--cap POINTS] [--stop-at PERCENT] [--expect FILE]... [--forbid WORD]... [--over-cap]
                                             starts it by hand; it runs on by itself (--here: in this shell)
    python pilot.py unwatch NAME
    python pilot.py key NAME KEY [KEY...]     enter, esc, ctrl+c, up, down, tab, y, n, 1, shift+tab ...
    python pilot.py read NAME [--lines N] [--all]
    python pilot.py wait NAME [--quiet S] [--timeout S] [--until REGEX] [--lines N]
    python pilot.py close NAME

Everything goes through kitty's remote control (kitten @) with the pilot's own password (~/.config/kitty/pilot-rc.pw),
which kitty lets reach only the windows this opened (pilot-rc-check.py there). Run it from a shell inside kitty:
kitty's address is in KITTY_LISTEN_ON there. Python stdlib only.

The watch reads the window's Codex session log (~/.codex/sessions), which shows what the screen can't: the 5-hour
limit after every model call, each tool called, and how a turn ended. On screen a hung tool shows "esc to interrupt"
just as work does. On 2026-12-17 a piloted Codex spent half the 5-hour limit in a morning, 36 of its model calls only
waiting on an image tool that kept failing, and left almost nothing; nothing the pilot watched could have told.
A window's job is its life: its watch's points carry over when a watch starts again on it, and a stop at its cap holds
until Jacob allows more. What the pilot knows of each window (its folder, its log, its watch) is kept in
%LOCALAPPDATA%\\kitty-pilot.
"""

import argparse
import datetime
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HOME = Path(os.environ.get('USERPROFILE') or Path.home())
CONFIG = Path(os.environ.get('KITTY_CONFIG_DIRECTORY') or HOME / '.config' / 'kitty')
PASSWORD = CONFIG / 'pilot-rc.pw'
POWERSHELL = 'C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'
AGENTS = {'grok': 'grok', 'codex': 'codex.cmd'}  # codex.cmd: PowerShell may refuse npm's codex.ps1
PLAIN_ARG = re.compile(r'[A-Za-z0-9_./:=,+-]+')
NAME = re.compile(r'[A-Za-z0-9_-]{1,40}')
KITTEN_S = 15
ENTER_AFTER_S = 0.5  # a paste and its Enter apart: Codex takes keys that come too fast after typing as part of it
# On screen while an agent works: Codex's "Working (12s • esc to interrupt)", Grok Build's spinner line likewise.
BUSY = re.compile(r'esc to (?:interrupt|cancel|stop)|ctrl\+c to (?:interrupt|cancel|stop)', re.I)
# A question on screen waiting for an answer: Codex's approvals ("Would you like to run the following command?" or
# "... make the following edits?", a numbered list of answers, each with its key, over "Press enter to confirm or esc
# to cancel"), Codex's folder trust ("Press enter to continue") and Grok Build's. Before 2026-12-15 wait took the
# footer's "esc to cancel" for work and sat out its whole timeout while Codex waited for a yes (tried: 150 s of 150).
# Looked for in the screen's last rows only, where the prompt sits, and only once the screen stands still.
ASKING = re.compile(r'Press enter to (?:confirm|continue)|Do you trust the (?:contents|files) of this', re.I)
ASKING_ROWS = 30
ASKING_STILL_S = 1.5

# What the pilot knows of each window, by its name, in STATE: NAME.json (its folder, its last prompt and its Codex log,
# written by open and send), NAME.watch.json (its watch's tally, written by the watch alone), NAME.watch.log (what the
# watch said, a line of JSON each), NAME.seen (how much of that wait has shown) and NAME.unwatch (asks the watch to end).
STATE = Path(os.environ.get('KITTY_PILOT_STATE') or Path(os.environ.get('LOCALAPPDATA') or HOME) / 'kitty-pilot')
CODEX_SESSIONS = Path(os.environ.get('CODEX_HOME') or HOME / '.codex') / 'sessions'
# The watch's limits, from the prototype that ran on 2026-12-17's second job.
CAP_POINTS = 10.0  # what a job may use of Codex's 5-hour limit, in points of it, unless the watch is given another
CAP_MOST = 50.0  # a cap above this is a percentage taken for points: --stop-at is the percentage
SAY_EVERY_POINTS = 2.0
WAITS_WARN, WAITS_STOP = 4, 7  # Codex's wait tool called again and again: each call sends the whole conversation
QUIET_WARN_S = 420.0  # an open turn with nothing new in its log this long
NO_USAGE_WARN_S = 180.0  # an open turn at work with no reading of the limit: Codex's log may have changed
NO_LOG_WARN_S = 60.0  # a prompt sent, and no log for it
LOOK_EVERY_S = 2.0
BEAT_S = 3.0  # the watch writes that it's alive this often
ALIVE_S = 20.0  # and is taken for gone after this long without
WINDOW_EVERY_S = 30.0  # how often it checks that its window is still open
ESCAPE_TAKES_S = 20.0  # an escape that hasn't ended the turn by then is pressed again, once
LOG_APPEARS_S = 15.0  # Codex writes a conversation's log as its first prompt is sent
MADE_SLACK_S = 0.25  # a file's time against the clock's: both are this PC's, so only rounding parts them
TAIL_BYTES = 400_000
SAID_CHARS = 300
# A watch runs as a process of its own, started by send (or watch) and outliving it (Jacob, 2026-12-17: "does it have
# to refuse prompts? can we make the watches start automatically?").
WATCH_STARTS_S = 10.0  # one that hasn't begun by then didn't start
IDLE_END_S = 3 * 3600.0  # no turn open and nothing new in its log this long: it ends, and the next prompt starts one
KITTY_GONE_LOOKS = 10  # window checks in a row that kitty didn't answer (5 minutes): it ends
GAP_KEPT_S = 1800.0  # one started this soon after the job's last watch beat counts from that one's last reading
WATCH_COMMAND = [sys.executable, str(Path(__file__).resolve())]  # how it's started (the tests start their own)


class PilotError(Exception):
    pass


def kitten():
    install = os.environ.get('KITTY_INSTALLATION_DIR')
    if install and (Path(install) / 'bin' / 'kitten.exe').exists():
        return str(Path(install) / 'bin' / 'kitten.exe')
    default = Path('C:/Program Files/kitty/bin/kitten.exe')
    return str(default) if default.exists() else 'kitten'


def to():
    address = os.environ.get('KITTY_LISTEN_ON')
    if not address:
        raise PilotError('KITTY_LISTEN_ON is not set: run this from a shell inside kitty')
    return address


def rc(*args, data=None, check=True):
    if not PASSWORD.exists():
        raise PilotError(f'no pilot password at {PASSWORD}: see ~/.claude/skills/kitty-pilot/SKILL.md')
    done = subprocess.run([kitten(), '@', '--to', to(), '--password-file', str(PASSWORD), *args],
                          input=data, capture_output=True, timeout=KITTEN_S,
                          creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    out = done.stdout.decode('utf-8', 'replace')
    err = done.stderr.decode('utf-8', 'replace').strip()
    if check and done.returncode != 0:
        if 'No matching windows' in err or 'No matching' in err:
            raise PilotError('no such pilot window (pilot.py ls lists them)')
        raise PilotError(err or f'kitten @ {args[0]} failed ({done.returncode})')
    return out


def match_of(name):
    if not NAME.fullmatch(name or ''):
        raise PilotError(f'not a pilot name: {name!r} (letters, digits, - and _)')
    return f'var:jarvis_pilot=^{name}$'


def windows():
    """The pilot's windows: [{name, id, title, cwd, focused, agent}]."""
    try:
        listed = json.loads(rc('ls', '--match', 'var:jarvis_pilot') or '[]')
    except PilotError as exc:
        if 'no such pilot window' in str(exc):
            return []
        raise
    found = []
    for os_window in listed:
        for tab in os_window.get('tabs', []):
            for w in tab.get('windows', []):
                user = w.get('user_vars') or {}
                if 'jarvis_pilot' not in user:
                    continue
                cmd = (w.get('cmdline') or [''])[-1]
                found.append({'name': user['jarvis_pilot'], 'id': w.get('id'), 'title': w.get('title'),
                              'cwd': w.get('cwd'), 'focused': w.get('is_focused'), 'agent': cmd.split(' ')[0],
                              'tab': tab.get('title')})
    return found


# --- what the pilot knows of each window ---------------------------------------------------------------------------

def record_path(name):
    return STATE / f'{name}.json'


def watch_path(name):
    return STATE / f'{name}.watch.json'


def watch_log_path(name):
    return STATE / f'{name}.watch.log'


def seen_path(name):
    return STATE / f'{name}.seen'


def unwatch_path(name):
    return STATE / f'{name}.unwatch'


def load(path):
    for attempt in range(4):
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            return data if isinstance(data, dict) else {}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):  # caught mid-replace (Windows)
            time.sleep(0.05)
    return {}


def save(path, data):
    STATE.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f'{path.name}.{os.getpid()}.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    for attempt in range(40):
        try:
            os.replace(temp, path)
            return
        except PermissionError:  # Windows refuses to replace a file another process has open this instant
            time.sleep(0.05)
    os.replace(temp, path)


def gone(path):
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def agent_of(command):
    command = str(command or '')
    return 'codex' if command.startswith('codex') else 'grok' if command.startswith('grok') else command


def record_of(name, listed=None):
    """What the pilot knows of window `name`: {name, id, agent, cwd, opened_at, sent_at, log}. Made from kitty's list
    for a window an older pilot opened, and made anew when the name now belongs to another window."""
    listed = windows() if listed is None else listed
    live = next((w for w in listed if w['name'] == name), None)
    if live is None:
        raise PilotError(f'no pilot window named {name} (pilot.py ls lists them)')
    record = load(record_path(name))
    if record.get('id') != live['id']:
        record = {'name': name, 'id': live['id'], 'agent': agent_of(live.get('agent')), 'cwd': live.get('cwd'),
                  'opened_at': None}
        save(record_path(name), record)
    return record


def alive(watched):
    """Whether a watch's record (NAME.watch.json) belongs to a watch still running."""
    return bool(watched) and not watched.get('ended') and time.time() - (watched.get('beat') or 0) < ALIVE_S


def same_job(watched, record):
    """Whether a watch's record is of this window's job: the same window, opened at the same time (kitty numbers its
    windows from 1 again when it starts again)."""
    return (bool(watched) and bool(record) and watched.get('id') == record.get('id')
            and watched.get('opened_at') == record.get('opened_at'))


# --- Codex's session logs ------------------------------------------------------------------------------------------

def made_at(path):
    stat = os.stat(path)
    return getattr(stat, 'st_birthtime', stat.st_ctime)  # when it was made: st_ctime on Windows before Python 3.12


def codex_logs(since):
    """Codex's session logs made at `since` or after, oldest first. Codex keeps them in sessions/YYYY/MM/DD, by local
    date, and writes a conversation's log as its first prompt is sent (2026-12-17: made at 12:01:56.856, its prompt
    sent then; Codex had started at 12:01:49)."""
    days, day, now = set(), since - 86400, time.time()  # a day early too: near midnight, its folder may be UTC's date
    while day <= now + 86400 and len(days) < 10:
        days.add(time.strftime('%Y/%m/%d', time.localtime(day)))
        day += 86400
    found = []
    for folder in sorted(days):
        try:
            paths = list((CODEX_SESSIONS / folder).glob('rollout-*.jsonl'))
        except OSError:
            continue
        for path in paths:
            try:
                made = made_at(path)
            except OSError:
                continue
            if made >= since - MADE_SLACK_S:
                found.append((made, str(path)))
    return [path for made, path in sorted(found)]


_FOLDERS = {}


def log_folder(path):
    """The folder Codex worked in, from its log's first line (session_meta)."""
    if path not in _FOLDERS:
        try:
            with open(path, 'rb') as file:
                first = json.loads(file.readline() or b'{}')
        except (OSError, ValueError):
            return None
        meta = first.get('payload') if isinstance(first, dict) else None
        if first.get('type') != 'session_meta' or not isinstance(meta, dict):
            return None
        _FOLDERS[path] = meta.get('cwd')
    return _FOLDERS[path]


def same_folder(a, b):
    return bool(a and b) and os.path.normcase(os.path.normpath(str(a))) == os.path.normcase(os.path.normpath(str(b)))


def logs_of_others(name):
    taken = set()
    try:
        records = list(STATE.glob('*.json'))
    except OSError:
        return taken
    for path in records:
        if '.' not in path.stem and path.stem != name:
            log = load(path).get('log')
            if log:
                taken.add(log)
    return taken


def logs_in_folder(record, since):
    others = logs_of_others(record['name'])
    return [p for p in codex_logs(since) if p not in others and same_folder(log_folder(p), record.get('cwd'))]


def find_log(record):
    """The Codex log of the window's conversation, or None (not Codex, or no prompt sent yet). The one made in its folder
    since its last prompt, if just one was: a new conversation (its first prompt, or one after /new). Else the one
    found before, else the newest made in its folder since it opened."""
    if record.get('agent') != 'codex':
        return None
    sent = record.get('sent_at')
    if sent:
        fresh = logs_in_folder(record, sent)
        if len(fresh) == 1:
            return fresh[0]
        if len(fresh) > 1:  # two new conversations in one folder at once: only one bound at its send can be told apart
            return record.get('log') if record.get('log') in fresh else None
    if record.get('log') and os.path.exists(record['log']):
        return record['log']
    found = logs_in_folder(record, record.get('opened_at') or (sent or time.time()) - 86400)
    return found[-1] if found else None


def await_log(record, wait_s=None, every=0.5):
    """The log Codex starts for a conversation's first prompt, made since it was sent; None if none comes in `wait_s`
    (LOG_APPEARS_S), or two do, in the same folder."""
    deadline = time.time() + (LOG_APPEARS_S if wait_s is None else wait_s)
    while True:
        fresh = logs_in_folder(record, record['sent_at'])
        if len(fresh) == 1:
            return fresh[0]
        if len(fresh) > 1 or time.time() >= deadline:
            return None
        time.sleep(every)


def when(row):
    """A log row's time in seconds since 1970 (Codex writes UTC, as 2026-12-17T10:01:56.857Z), or None."""
    try:
        return datetime.datetime.fromisoformat(str(row.get('timestamp')).replace('Z', '+00:00')).timestamp()
    except ValueError:
        return None


def payload_of(row):
    payload = row.get('payload')
    return payload if isinstance(payload, dict) else {}


def parse(lines):
    rows = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def tail_rows(path, size=TAIL_BYTES):
    try:
        with open(path, 'rb') as file:
            length = file.seek(0, os.SEEK_END)
            file.seek(max(0, length - size))
            data = file.read()
    except OSError:
        return []
    lines = data.split(b'\n')
    return parse(lines[1:] if len(data) >= size else lines)


class Follow:
    """The rows written to one log since the last look: whole lines only, since Codex may be writing the last."""

    def __init__(self, path, from_end=False):
        self.path = path
        self.at = os.path.getsize(path) if from_end else 0

    def rows(self):
        try:
            with open(self.path, 'rb') as file:
                file.seek(self.at)
                data = file.read()
        except OSError:
            return []
        end = data.rfind(b'\n') + 1
        self.at += end
        return parse(data[:end].split(b'\n'))


def limit_of(row):
    """The 5-hour limit in one of Codex's usage rows: (used percent, when its window resets), or None."""
    payload = payload_of(row)
    if payload.get('type') != 'token_count':
        return None
    limits = payload.get('rate_limits') or {}
    spans = [limits.get('primary') or {}, limits.get('secondary') or {}]
    five = next((span for span in spans if span.get('window_minutes') == 300), spans[0])
    used = five.get('used_percent')
    if isinstance(used, bool) or not isinstance(used, (int, float)):
        return None
    return float(used), five.get('resets_at')


def limit_now(newest=4):
    """The 5-hour limit as Codex last read it in any session's log: its used percent (0 if its window has reset since),
    or None. The percentage is the account's, so every Codex session moves it."""
    try:
        paths = sorted(CODEX_SESSIONS.glob('*/*/*/rollout-*.jsonl'), key=os.path.getmtime)[-newest:]
    except OSError:
        return None
    best = None
    for path in paths:
        for row in tail_rows(path):
            reading, at = limit_of(row), when(row)
            if reading and at and (best is None or at > best[0]):
                best = (at, reading)
    if best is None:
        return None
    used, resets = best[1]
    if isinstance(resets, (int, float)) and resets <= time.time():
        return 0.0
    return used


class Spend:
    """The points of the 5-hour limit a job has used, from the readings in its log. When the limit's window resets, the
    reading falls, and the new window's points count on top."""

    def __init__(self, base=None):
        self.last = base
        self.points = 0.0

    def read(self, used):
        if self.last is not None:
            self.points += used - self.last if used >= self.last else used
        self.last = used


# --- the watch -----------------------------------------------------------------------------------------------------

class Watch:
    """Holds one Codex window's job to its limits, from the window's session log. It says what the parent would act on
    (on stdout, and in NAME.watch.log for wait) and presses escape at a hard limit: the job's cap in points of the
    5-hour limit, Codex calling its wait tool again and again, or a word the job may not touch. It runs until it stops
    the job, the window closes, unwatch, kitty stops answering, or nothing happens in the window for hours."""

    def __init__(self, name, cap=CAP_POINTS, expect=(), forbid=(), over_cap=False, out=None, clock=time.monotonic,
                 stop_at=None):
        match_of(name)
        if not (isinstance(cap, (int, float)) and math.isfinite(cap) and cap > 0):
            raise PilotError('the cap is a number of points above 0')
        if cap > CAP_MOST:
            raise PilotError(f'a cap of {cap:g} points is most of the 5-hour limit: the cap is what this job may use '
                             f'({CAP_POINTS:g} is usual); to stop when the limit reaches a percentage, --stop-at')
        if stop_at is not None and not (isinstance(stop_at, (int, float)) and 0 < stop_at <= 100):
            raise PilotError('--stop-at is a percentage of the 5-hour limit, above 0 and at most 100')
        self.name, self.cap, self.over_cap, self.stop_at = name, float(cap), over_cap, stop_at
        self.expect = [str(path) for path in expect]
        self.forbid = [str(word).lower() for word in forbid if str(word).strip()]
        self.out = out or sys.stdout
        self.clock = clock
        self.ended = None

    def run(self, every=None, sleep=time.sleep):
        every = LOOK_EVERY_S if every is None else every
        self.begin()
        try:
            while self.look():
                sleep(every)
        except KeyboardInterrupt:
            self.end('stopped by hand', 'end')
        return 3 if self.stopping else 0

    def begin(self):
        self.record = record_of(self.name)
        if self.record.get('agent') != 'codex':
            raise PilotError(f"{self.name} isn't a Codex window: the watch reads only Codex's log so far")
        before = load(watch_path(self.name))
        job = same_job(before, self.record)
        if job:
            if alive(before):
                raise PilotError(f'a watch is running on {self.name} already: pilot.py unwatch {self.name} first')
            if before.get('capped') and not self.over_cap:
                raise PilotError(capped_note(self.name, before))
        # A watch started again on the window's job carries on its count: its points so far, and its last reading if
        # it beat lately, so what Codex spent between the two counts too. Not after a stop at the cap that Jacob let
        # go on (--over-cap): the new cap counts from now.
        kept = job and not self.over_cap
        STATE.mkdir(parents=True, exist_ok=True)
        gone(unwatch_path(self.name))
        gone(seen_path(self.name))
        watch_log_path(self.name).write_text('', encoding='utf-8')
        self.wall_started = time.time()
        self.started = self.clock()
        reading = limit_now()
        base, last = reading, before.get('used') if kept else None
        if (isinstance(last, (int, float)) and not isinstance(last, bool)
                and self.wall_started - (before.get('at') or 0) < GAP_KEPT_S):
            base = float(last)
        self.spend = Spend(base)
        self.spend.points = self.carried = float(before.get('points') or 0) if kept else 0.0
        self.calls = int(before.get('calls') or 0) if kept else 0
        self.responses, self.last_usage, self.last_sent = set(), None, None
        self.follow, self.turn, self.stopping = None, None, None
        self.heard = self.started
        self.said_step = math.floor(self.carried / SAY_EVERY_POINTS)
        self.waits, self.escapes, self.misses = 0, 0, 0
        self.made, self.warned = set(), {'half'} if self.carried >= self.cap / 2 else set()
        self.beat_at = self.started
        self.window_at = self.started
        begun = f"watching{' again' if kept else ''}, cap {self.cap:g} points" + (
            f', {self.carried:g} of them spent in this job before' if self.carried else '')
        if base is None:
            self.say(f'{begun}: no reading of the 5-hour limit yet, so they count from its first')
        else:
            left = base + self.cap - self.carried
            by = left if self.stop_at is None else min(left, self.stop_at)
            shown = base if reading is None else reading
            self.say(f'{begun}: the 5-hour limit is at {shown:g}% now, so it stops by {by:g}%')
        self.beat()

    def look(self):
        """One look at the log, the files and the window: False once the watch is over."""
        now = self.clock()
        if unwatch_path(self.name).exists():
            return self.end(f'unwatched: {self.tally()}', 'end')
        record = load(record_path(self.name))
        if record.get('id') == self.record['id']:
            self.record = record  # send keeps the time of its last prompt, and the log, here
        log = find_log(self.record)
        if log and (self.follow is None or log != self.follow.path):
            self.open(log)
        if self.follow:
            for row in self.follow.rows():
                self.take(row, now)
                if self.ended:
                    return False
        self.files()
        self.warnings(now)
        if self.turn is None and not self.stopping and now - self.heard >= IDLE_END_S:
            return self.end(f'nothing to watch for {IDLE_END_S / 3600:g} hours: the next prompt to it starts a watch '
                            f'again. {self.tally()}', 'end')
        if self.stopping and not self.ended:
            self.escape_again(now)
        if not self.ended and now - self.window_at >= WINDOW_EVERY_S:
            self.window_at = now
            self.window_check()
        if not self.ended and now - self.beat_at >= BEAT_S:
            self.beat()
        return not self.ended

    def open(self, log):
        made = made_at(log)
        begun_before = made < self.wall_started - MADE_SLACK_S
        self.follow = Follow(log, from_end=begun_before)
        if begun_before:  # a conversation the watch joins: a turn still open in it is this job's
            open_turn = None
            for row in tail_rows(log):
                what = payload_of(row).get('type')
                if what == 'task_started':
                    open_turn = payload_of(row).get('turn_id') or ''
                elif what in ('task_complete', 'turn_aborted'):
                    open_turn = None
            if open_turn is not None and self.turn is None:
                self.turn = self.new_turn(open_turn or None)
        self.say(f'following {Path(log).name}' + (', from its end: a conversation begun before the watch'
                                                  if begun_before else ''))

    def new_turn(self, turn_id):
        return {'id': turn_id, 'at': self.clock(), 'wall': time.time(), 'points': self.spend.points,
                'calls': self.calls, 'usage': False}

    def take(self, row, now):
        self.heard = now
        self.warned.discard('quiet')
        payload = payload_of(row)
        what = payload.get('type')
        if row.get('type') == 'token_usage_record':  # one for each model call (Codex 0.177)
            response = payload.get('response_id')
            if response is None or response not in self.responses:
                self.responses.add(response)
                self.calls += 1
            self.last_sent = (payload.get('usage') or {}).get('input_tokens', self.last_sent)
        elif what == 'token_count':
            if self.turn:
                self.turn['usage'] = True
            if not self.responses:  # a Codex that writes no usage records: its usage events, less the repeats
                last = (payload.get('info') or {}).get('last_token_usage')
                if last and last != self.last_usage:
                    self.calls += 1
                    self.last_sent = last.get('input_tokens', self.last_sent)
                self.last_usage = last
            reading = limit_of(row)
            if reading:
                self.spend.read(reading[0])
                self.on_points()
        elif what in ('function_call', 'custom_tool_call'):
            self.on_tool(payload)
        elif what == 'task_started':
            self.turn = self.new_turn(payload.get('turn_id'))
            self.waits = 0
        elif what == 'task_complete':
            self.turn_over('done', payload.get('last_agent_message'))
        elif what == 'turn_aborted':
            if self.stopping:
                self.turn_over('capped' if self.stopping['capped'] else 'stopped', self.stopping['why'])
            else:
                self.turn_over('interrupted, not by the watch', payload.get('reason'))
        elif what in ('error', 'stream_error'):
            message = str(payload.get('message') or payload.get('error') or '').strip()[:SAID_CHARS]
            self.say(f"{'error' if what == 'error' else 'connection trouble'}: {message}",
                     'warn' if what == 'error' else 'note')
            if self.turn and what == 'error':
                self.turn['error'] = message

    def on_points(self):
        points = self.spend.points
        if self.stop_at is not None and self.spend.last >= self.stop_at and points < self.cap:
            if not self.stopping:
                self.stop(f'the 5-hour limit reached {self.spend.last:g}%, its stop', capped=True)
            return
        if points >= self.cap:
            if not self.stopping:
                self.stop(f'{points:g} of its {self.cap:g} points spent', capped=True)
            return
        if points >= self.cap / 2 and 'half' not in self.warned:
            self.warned.add('half')
            self.say(f'half its cap spent: {self.tally()}', 'warn')
            self.said_step = max(self.said_step, math.floor(points / SAY_EVERY_POINTS))
        step = math.floor(points / SAY_EVERY_POINTS)
        if step > self.said_step:
            self.said_step = step
            sent = f', the last sent {self.last_sent:,} tokens' if isinstance(self.last_sent, int) else ''
            self.say(f'{self.tally()}, the limit at {self.spend.last:g}%{sent}')

    def on_tool(self, payload):
        name = str(payload.get('name') or '')
        given = payload.get('arguments') or payload.get('input') or ''
        hit = next((word for word in self.forbid if word in f'{name} {given}'.lower()), None)
        if hit and not self.stopping:
            self.stop(f'it reached for "{hit}", which this job may not use')
            return
        if 'message_to_user' in name:  # Codex telling its user something mid-turn: the parent is that user
            try:
                message = json.loads(given).get('message') if isinstance(given, str) else given.get('message')
            except (ValueError, AttributeError):
                message = given
            self.say(f'Codex says: {str(message or given).strip()[:SAID_CHARS]}', 'warn')
        self.waits = self.waits + 1 if name == 'wait' else 0
        if self.waits == WAITS_WARN:
            self.say(f'{WAITS_WARN} waits in a row, each a full model call: at {WAITS_STOP} it is stopped', 'warn')
        elif self.waits >= WAITS_STOP and not self.stopping:
            self.stop(f'{self.waits} waits in a row')

    def stop(self, why, capped=False):
        self.stopping = {'why': why, 'capped': capped, 'at': self.clock(), 'wall': time.time()}
        self.escapes = 1
        self.say(f'STOPPING {self.name}: {why}; {self.press()}. {self.tally()}', 'stop')
        self.beat()

    def press(self):
        try:
            key(self.name, ['escape'])
            return 'escape pressed'
        except (PilotError, subprocess.TimeoutExpired, OSError) as exc:
            return f'escape could not be pressed ({exc})'

    def escape_again(self, now):
        if now - self.stopping['at'] < ESCAPE_TAKES_S * self.escapes:
            return
        if self.escapes < 2:
            self.escapes += 1
            self.say(f'its turn has not ended {ESCAPE_TAKES_S:g} s after escape; {self.press()} again', 'warn')
        else:
            self.end(f"escape did not end its turn: look at its window. {self.tally()}", 'end')

    def turn_over(self, how, detail):
        turn = self.turn or {'at': self.started, 'points': 0.0, 'calls': 0}
        minutes = (self.clock() - turn['at']) / 60
        line = (f"{how}: this turn {self.spend.points - turn['points']:g} points, {self.calls - turn['calls']} calls, "
                f"{minutes:.0f} min; {self.tally()}")
        detail = str(detail or '').strip()
        if how == 'done' and detail:
            line += f'. Codex: {detail[:SAID_CHARS]}'
        elif detail and detail not in how:
            line += f' ({detail[:SAID_CHARS]})'
        self.turn = None
        self.waits = 0
        if self.stopping:
            self.end(line, 'end')
        else:
            self.say(line, 'end')
            self.beat()

    def files(self):
        for want in self.expect:
            if want in self.made:
                continue
            path = Path(want) if os.path.isabs(want) else Path(self.record.get('cwd') or '.') / want
            try:
                changed = path.stat().st_mtime
            except OSError:
                continue
            if changed >= self.wall_started - 2:
                self.made.add(want)
                self.say(f'made {want}')

    def warnings(self, now):
        if self.turn and not self.stopping:
            if now - self.heard >= QUIET_WARN_S and 'quiet' not in self.warned:
                self.warned.add('quiet')
                self.say(f'nothing new in its log for {(now - self.heard) / 60:.0f} minutes: on screen a hung tool '
                         f'looks like work', 'warn')
            if (not self.turn['usage'] and now - self.turn['at'] >= NO_USAGE_WARN_S and self.heard > self.turn['at']
                    and 'usage' not in self.warned):
                self.warned.add('usage')
                self.say(f"no reading of the limit in {NO_USAGE_WARN_S / 60:.0f} minutes of work: Codex's log may "
                         f"have changed with an update, so its cap can't be checked", 'warn')
        sent = self.record.get('sent_at')
        if self.follow is None and sent and time.time() - sent >= NO_LOG_WARN_S and 'log' not in self.warned:
            self.warned.add('log')
            self.say(f"a prompt went at {time.strftime('%H:%M', time.localtime(sent))}, and no Codex log has appeared "
                     f"for its folder: its cap can't be checked", 'warn')

    def window_check(self):
        try:
            listed = windows()
        except (PilotError, subprocess.TimeoutExpired, OSError) as exc:
            self.misses += 1
            if self.misses == 3:
                self.say(f'kitty is not answering ({exc}): escape could not be pressed now', 'warn')
            elif self.misses >= KITTY_GONE_LOOKS:  # kitty closed: its windows, Codex's too, went with it
                self.end(f'kitty has not answered for {self.misses * WINDOW_EVERY_S / 60:.0f} minutes: the watch ends. '
                         f'{self.tally()}', 'end')
            return
        self.misses = 0
        if not any(w['name'] == self.name and w['id'] == self.record['id'] for w in listed):
            self.end(f'its window is closed. {self.tally()}', 'end')

    def tally(self):
        return f'{self.spend.points:g} of {self.cap:g} points, {self.calls} calls'

    def say(self, text, kind='note'):
        stamp = time.strftime('%H:%M')
        print(f'{stamp} {self.name}: {text}', file=self.out, flush=True)
        line = json.dumps({'at': time.time(), 'kind': kind, 'text': f'{stamp} {text}'}, ensure_ascii=False)
        with open(watch_log_path(self.name), 'a', encoding='utf-8') as file:
            file.write(line + '\n')

    def beat(self):
        self.beat_at = self.clock()
        try:
            self.write_tally()
        except OSError as exc:  # the next beat tries again; send takes the watch for gone after ALIVE_S without one
            print(f"{time.strftime('%H:%M')} {self.name}: its tally could not be written ({exc})", file=self.out,
                  flush=True)

    def write_tally(self):
        save(watch_path(self.name), {
            'id': self.record['id'], 'opened_at': self.record.get('opened_at'), 'pid': os.getpid(),
            'beat': 0 if self.ended else time.time(), 'at': time.time(), 'ended': self.ended,
            'started': self.wall_started, 'cap': self.cap, 'stop_at': self.stop_at, 'expect': self.expect,
            'forbid': self.forbid, 'over_cap': self.over_cap, 'carried': self.carried, 'points': self.spend.points,
            'used': self.spend.last, 'calls': self.calls, 'log': self.follow.path if self.follow else None,
            'stopped': self.stopping, 'capped': bool(self.stopping and self.stopping['capped'])})

    def end(self, line, kind):
        self.say(line, kind)
        self.ended = line
        self.beat()
        gone(unwatch_path(self.name))
        return False


def unwatch(name, wait_s=10.0):
    """Asks the window's watch to end, and waits for it to: what it says then."""
    match_of(name)
    if not alive(load(watch_path(name))):
        return f'no watch is running on {name}'
    STATE.mkdir(parents=True, exist_ok=True)
    unwatch_path(name).write_text('', encoding='utf-8')
    deadline = time.time() + wait_s
    while time.time() < deadline:
        watched = load(watch_path(name))
        if not alive(watched):
            return (f"unwatched {name}: {watched.get('points', 0):g} of {watched.get('cap', 0):g} points, "
                    f"{watched.get('calls', 0)} calls")
        time.sleep(0.3)
    return f"{name}'s watch did not answer in {wait_s:g} s (its process {load(watch_path(name)).get('pid')})"


def capped_note(name, watched):
    return (f"{name} was stopped at its cap of {watched.get('cap', 0):g} points: going past a cap is Jacob's to allow; "
            f"with his word, pilot.py watch {name} --over-cap --cap POINTS (the points it may use from then on)")


def settings_of(watched):
    """A job's watch settings, from its last watch's record: the watch that carries the job on keeps them."""
    found = {}
    for key in ('cap', 'stop_at'):
        value = watched.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            found[key] = float(value)
    for key in ('expect', 'forbid'):
        if isinstance(watched.get(key), list) and watched[key]:
            found[key] = [str(value) for value in watched[key]]
    return found


def merged(settings, given):
    """A job's settings with those given: a cap or a stop given takes the place of its own; files to expect and words
    to forbid are added to its own, never taken away."""
    out = dict(settings)
    for key in ('cap', 'stop_at'):
        if given.get(key) is not None:
            out[key] = float(given[key])
    for key in ('expect', 'forbid'):
        have = list(out.get(key) or [])
        for value in given.get(key) or []:
            value = str(value).lower() if key == 'forbid' else str(value)
            if value.strip() and value not in have:
                have.append(value)
        if have:
            out[key] = have
    return out


def watch_args(name, settings, over_cap=False):
    args = ['watch', name, '--here']
    for key, flag in (('cap', '--cap'), ('stop_at', '--stop-at')):
        if settings.get(key) is not None:
            args.append(f'{flag}={float(settings[key])!r}')
    args += [f'--expect={path}' for path in settings.get('expect') or []]
    args += [f'--forbid={word}' for word in settings.get('forbid') or []]
    return args + (['--over-cap'] if over_cap else [])


def spawn(args):
    """`pilot.py ARGS` as a process of its own that outlives this one: no window, its errors in NAME.watch.err, and
    out of the job of the shell that ran this where Windows allows it. A kitty shell's job ends everything in it as
    kitty closes; Codex goes with kitty, and a watch left without kitty ends itself."""
    STATE.mkdir(parents=True, exist_ok=True)
    command = [*WATCH_COMMAND, *args]
    with open(STATE / f'{args[1]}.watch.err', 'wb') as err:
        options = {'stdin': subprocess.DEVNULL, 'stdout': subprocess.DEVNULL, 'stderr': err, 'close_fds': True,
                   'cwd': str(STATE)}  # never a project's folder: Windows won't delete a folder a process stands in
        if os.name != 'nt':
            return subprocess.Popen(command, start_new_session=True, **options)
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        try:
            return subprocess.Popen(command, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, **options)
        except OSError:  # a job that keeps what's started in it: the watch is kitty's, and ends with it
            return subprocess.Popen(command, creationflags=flags, **options)


def why_not(name):
    """The last thing a watch that didn't start wrote to its errors."""
    try:
        lines = (STATE / f'{name}.watch.err').read_text(encoding='utf-8', errors='replace').strip().splitlines()
    except OSError:
        return ''
    return lines[-1].removeprefix('pilot: ').strip() if lines else ''


def start_watch(name, settings=None, over_cap=False, wait_s=None):
    """Starts window `name`'s watch in the background, and waits for it to begin: its first line. One that can't start
    says why; one that hasn't begun in WATCH_STARTS_S is ended."""
    settings = settings or {}
    Watch(name, settings.get('cap', CAP_POINTS), settings.get('expect', ()), settings.get('forbid', ()), over_cap,
          stop_at=settings.get('stop_at'))  # a cap or stop it would refuse, refused here
    wait_s = WATCH_STARTS_S if wait_s is None else wait_s
    began = time.time()
    process = spawn(watch_args(name, settings, over_cap))
    deadline = time.monotonic() + wait_s
    while True:
        watched = load(watch_path(name))
        if (watched.get('started') or 0) >= began - 1 and alive(watched):
            heard = Heard(name)
            heard.at = 0
            heard.update()
            return heard.lines[0] if heard.lines else f'watching {name}'
        if process.poll() is not None:
            raise PilotError(f'its watch could not start: {why_not(name) or "it ended at once"}')
        if time.monotonic() >= deadline:
            process.kill()
            raise PilotError(f'its watch did not start in {wait_s:g} s: {why_not(name) or "no word from it"}')
        time.sleep(0.1)


def ensure_watch(name, record, given=None):
    """Before a prompt goes to Codex window `name`: its watch, started if none runs (with its job's settings and any
    given) or started again with settings it hasn't (its points kept). What was said of it, '' if nothing changed. A
    job stopped at its cap goes on only with Jacob's word, and one being stopped only once its turn has ended."""
    given = {key: value for key, value in (given or {}).items() if value not in (None, [], ())}
    watched = load(watch_path(name))
    job = same_job(watched, record)
    if job and watched.get('capped'):
        raise PilotError(capped_note(name, watched))
    running = job and alive(watched)
    if running and watched.get('stopped'):
        why = (watched['stopped'] or {}).get('why') or 'a limit'
        raise PilotError(f"{name}'s watch is stopping its turn ({why}): pilot.py wait {name} first")
    settings = settings_of(watched) if job else {}
    wanted = merged(settings, given)
    if running:
        if wanted == settings:
            return ''
        said = unwatch(name)
        if alive(load(watch_path(name))):
            raise PilotError(f'its watch would not end to take the new settings: {said}')
    return start_watch(name, wanted)


def watch_by_hand(name, given, over_cap=False):
    """pilot.py watch: the window's watch started in the background with the settings given, added to its job's."""
    record = record_of(name)
    if record.get('agent') != 'codex':
        raise PilotError(f"{name} isn't a Codex window: the watch reads only Codex's log so far")
    watched = load(watch_path(name))
    job = same_job(watched, record)
    if job and alive(watched):
        raise PilotError(f'a watch is running on {name} already: pilot.py unwatch {name} first')
    if job and watched.get('capped') and not over_cap:
        raise PilotError(capped_note(name, watched))
    given = {key: value for key, value in given.items() if value not in (None, [], ())}
    return start_watch(name, merged(settings_of(watched) if job else {}, given), over_cap)


# --- what wait reads -----------------------------------------------------------------------------------------------

class Turns:
    """The turns in one Codex log, for wait: when each began, and how it ended."""

    def __init__(self, path):
        self.path = path
        self.follow = Follow(path)
        self.turns = []

    def update(self):
        for row in self.follow.rows():
            payload = payload_of(row)
            what = payload.get('type')
            if what == 'task_started':
                self.turns.append({'id': payload.get('turn_id'), 'at': when(row) or 0.0, 'end': None})
                continue
            if what not in ('task_complete', 'turn_aborted', 'error') or not self.turns:
                continue
            turn = next((t for t in reversed(self.turns) if t['id'] == payload.get('turn_id')), self.turns[-1])
            if what == 'task_complete':
                turn['end'] = 'done'
            elif what == 'turn_aborted':
                turn['end'] = 'interrupted'
            else:
                turn['error'] = payload.get('message')

    def current(self, since):
        """The turn the last prompt began, or the one it went into if a turn was running: None till one is in the log."""
        fresh = [turn for turn in self.turns if turn['at'] >= since - 0.5]
        if fresh:
            return fresh[-1]
        if self.turns and self.turns[-1]['end'] is None:
            return self.turns[-1]
        return None


def ending_of(name, turn):
    """How a turn ended: an interruption the watch made is 'capped' or 'stopped'."""
    if turn['end'] == 'interrupted':
        stopped = load(watch_path(name)).get('stopped') or {}
        if (stopped.get('wall') or 0) >= turn['at'] - 1:
            return 'capped' if stopped.get('capped') else 'stopped'
    return turn['end']


class Heard:
    """What the watch said (NAME.watch.log) that no wait has shown yet."""

    def __init__(self, name):
        self.name = name
        try:
            self.at = int(seen_path(name).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            self.at = 0
        self.lines = []
        self.kinds = []

    def update(self):
        """Reads what's new: True if a warning came."""
        path = watch_log_path(self.name)
        try:
            with open(path, 'rb') as file:
                length = file.seek(0, os.SEEK_END)
                if self.at > length:  # a new watch began a new file
                    self.at = 0
                file.seek(self.at)
                data = file.read()
        except OSError:
            return False
        end = data.rfind(b'\n') + 1
        self.at += end
        warned = False
        for row in parse(data[:end].split(b'\n')):
            self.lines.append(str(row.get('text', '')))
            self.kinds.append(row.get('kind'))
            warned = warned or row.get('kind') == 'warn'
        return warned

    def settle(self, wait_s=4.0):
        """After a turn's end, waits briefly for the watch's line on it, so its tally is in what wait shows."""
        if not alive(load(watch_path(self.name))):
            self.update()
            return
        deadline = time.monotonic() + wait_s
        while time.monotonic() < deadline:
            self.update()
            if 'end' in self.kinds:
                return
            time.sleep(0.25)

    def keep(self):
        try:
            STATE.mkdir(parents=True, exist_ok=True)
            seen_path(self.name).write_text(str(self.at), encoding='utf-8')
        except OSError:
            pass


def cost_note(name):
    """For wait's first line: the job's tally from its watch."""
    record = load(record_path(name))
    if record.get('agent') != 'codex':
        return ''
    watched = load(watch_path(name))
    if not same_job(watched, record):
        return ', no watch'
    note = f", {watched.get('points', 0):g} of {watched.get('cap', 0):g} points, {watched.get('calls', 0)} calls"
    return note if alive(watched) else note + ', its watch has ended'


# --- opening, typing, reading ----------------------------------------------------------------------------------------

def open_agent(agent, name=None, cwd=None, kind='window', extra=()):
    if agent not in AGENTS:
        raise PilotError(f'agent is grok or codex, not {agent!r}')
    for arg in extra:
        if not PLAIN_ARG.fullmatch(arg):
            raise PilotError(f'agent arguments must be plain (letters, digits and _./:=,+-): {arg!r}')
    taken = {w['name'] for w in windows()}
    if name is None:
        n = 1
        while f'{agent}-{n}' in taken:
            n += 1
        name = f'{agent}-{n}'
    elif name in taken:
        raise PilotError(f'{name} is open already')
    match_of(name)
    folder = str(Path(cwd or os.getcwd()).resolve())
    command = ' '.join([AGENTS[agent], *extra])
    args = ['launch', '--type', kind, '--keep-focus', '--var', f'jarvis_pilot={name}', '--cwd', folder,
            '--window-title', f'{name} - {agent}', '--tab-title', name]
    parent = os.environ.get('KITTY_WINDOW_ID')
    if kind == 'window' and parent:
        args += ['--match', f'window_id:{parent}']  # beside the parent shell, in its tab
    args += [POWERSHELL, '-NoLogo', '-NoExit', '-Command', command]
    window_id = rc(*args).strip()
    if kind == 'window' and parent:
        to_grid(parent)
    window_id = int(window_id) if window_id.isdigit() else window_id
    save(record_path(name), {'name': name, 'id': window_id, 'agent': agent, 'cwd': folder, 'opened_at': time.time()})
    return {'name': name, 'id': window_id, 'agent': agent, 'command': command}


CLAUDE_PASSWORD = CONFIG / 'claude-rc.pw'


def to_grid(parent):
    """Into mc-rice's grid, as ctrl+shift+enter would open it (Jacob, 2026-12-15: a window launched beside the parent
    shell split Claude's own column three ways instead). The dashboard puts any window of its tab that it didn't open
    in the grid's next cell (dashboard.py adopt()) whenever it lays the tab out, and kitty doesn't lay out for a
    launched window, so this asks it to: the user variable mcrice_place set on Claude's own window, which the
    dashboard's watcher answers with arrange(), with the password Claude's mods have for set-user-vars (claude-rc.conf;
    the pilot's own can't set variables). No dashboard here: nothing happens, and the window stays a split."""
    if not CLAUDE_PASSWORD.exists():
        return
    subprocess.run([kitten(), '@', '--to', to(), '--password-file', str(CLAUDE_PASSWORD), 'set-user-vars',
                    '--match', f'id:{parent}', f'mcrice_place=pilot-{time.time_ns()}'],
                   capture_output=True, timeout=KITTEN_S, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


def screen(name, all_lines=False):
    args = ['get-text', '--match', match_of(name)]
    if all_lines:
        args += ['--extent', 'all']
    return rc(*args)


def tail(text, lines):
    rows = text.rstrip('\n').split('\n')
    while rows and not rows[-1].strip():
        rows.pop()
    return '\n'.join(rows[-lines:]) if lines else '\n'.join(rows)


# A picker the typed text opened ("$" opens Codex's skills, "@" its files, "/" its commands): Enter would pick from
# it instead of sending, so it's closed first.
PICKER = re.compile(r'enter (?:insert|select|to select)|esc (?:close|to close|dismiss)', re.I)


def send(name, text, enter=True, given=None):
    """Types `text` into the window, then presses Enter. A prompt to Codex starts the window's watch first if none runs
    (ensure_watch: `given` sets it), and its time (and the log Codex starts for a conversation's first prompt) is kept
    in NAME.json. (that log or None, what was said of the watch or '')"""
    match = match_of(name)
    record, started = None, ''
    if text and enter:
        record = record_of(name)
        if record.get('agent') == 'codex':
            started = ensure_watch(name, record, given)
            record['log'] = find_log(record) or record.get('log')  # the last prompt's, before this one moves the mark
        else:
            record = None
            if any(value not in (None, [], ()) for value in (given or {}).values()):
                started = f"{name} isn't Codex: a watch reads only Codex's log so far, so its settings went unused"
    sent_at = time.time()
    if text:
        # Grok Build drops a pasted line break, gluing the lines together: a space before each keeps them apart.
        text = text.replace('\r\n', '\n').replace('\n', ' \n')
        rc('send-text', '--match', match, '--bracketed-paste', 'auto', '--stdin', data=text.encode('utf-8'))
    if enter:
        if text:
            time.sleep(ENTER_AFTER_S)
            if PICKER.search(tail(screen(name), 12)):
                rc('send-key', '--match', match, 'escape')
                time.sleep(0.3)
        rc('send-text', '--match', match, '--stdin', data=b'\r')
    if record is None:
        return None, started
    record['sent_at'] = sent_at
    save(record_path(name), record)
    if not record.get('log'):
        record['log'] = await_log(record)
        if record['log']:
            save(record_path(name), record)
    return record.get('log'), started


def key(name, keys):
    """Presses the keys: what was said of a watch it started ('' if none). Enter sends what's typed in a Codex window
    (send --no-enter left a prompt there), so it's held as send holds a prompt."""
    match = match_of(name)
    started = ''
    if any(one.lower() in ('enter', 'return') for one in keys):
        record = record_of(name)
        if record.get('agent') == 'codex':
            started = ensure_watch(name, record)
    for one in keys:
        if one.lower() in ('enter', 'return'):
            rc('send-text', '--match', match, '--stdin', data=b'\r')
        else:
            rc('send-key', '--match', match, one)
        time.sleep(0.15)
    return started


def wait(name, quiet=8.0, timeout=1800.0, until=None, every=1.0):
    """Till the turn is over, a question waits for its answer ('asking'), the watch warns ('warned'), `until` shows
    ('matched'), or `timeout`: (how, its screen then, the watch's lines not shown before).

    A Codex turn's end comes from its log: 'done', 'interrupted', 'capped' or 'stopped' (the watch pressed escape at
    its cap or another limit) or 'error'. Grok Build's log isn't read yet, so its end is a screen that has stood still
    for `quiet` s with nothing on it saying it works: 'idle'. Codex's too, if its log can't be found."""
    pattern = re.compile(until, re.I | re.M) if until else None
    record = load(record_path(name))
    since = record.get('sent_at') or 0.0
    codex = record.get('agent') == 'codex' and bool(since)
    heard = Heard(name)
    turns, looked_for_log = None, 0.0
    started = time.monotonic()
    last, still_since = None, time.monotonic()
    while True:
        now_text = screen(name)
        now = time.monotonic()
        how, turn = None, None
        if pattern and pattern.search(now_text):
            how = 'matched'
        elif codex:
            if (turns is None or turns.current(since) is None) and now - looked_for_log >= 3.0:
                looked_for_log = now
                log = find_log(load(record_path(name)) or record)
                if log and (turns is None or turns.path != log):
                    turns = Turns(log)
            if turns:
                turns.update()
                turn = turns.current(since)
                if turn and turn['end']:
                    heard.settle()
                    time.sleep(min(every, 0.5))  # Codex's last words, onto its screen
                    how, now_text = ending_of(name, turn), screen(name)
        if how is None and heard.update():
            how = 'warned'
        if how is None:
            digest = hashlib.sha1(now_text.encode('utf-8', 'replace')).hexdigest()
            if digest != last:
                last, still_since = digest, now
            elif now - still_since >= ASKING_STILL_S and ASKING.search(tail(now_text, ASKING_ROWS)):
                how = 'asking'
            elif now - still_since >= quiet and not BUSY.search(now_text):
                how = 'error' if turn and turn.get('error') else 'idle'
            if how is None and now - started >= timeout:
                how = 'timeout'
        if how:
            heard.update()
            heard.keep()
            return how, now_text, heard.lines
        time.sleep(every)


def main(argv=None):
    parser = argparse.ArgumentParser(prog='pilot.py', description=__doc__.split('\n\n')[0])
    sub = parser.add_subparsers(dest='do', required=True)
    p = sub.add_parser('open')
    p.add_argument('agent', choices=sorted(AGENTS))
    p.add_argument('--name')
    p.add_argument('--cwd')
    kind = p.add_mutually_exclusive_group()
    kind.add_argument('--tab', dest='kind', action='store_const', const='tab')
    kind.add_argument('--os-window', dest='kind', action='store_const', const='os-window')
    sub.add_parser('ls')
    def settings(p):
        p.add_argument('--cap', type=float, help=f'points of the 5-hour limit the job may use ({CAP_POINTS:g} if none)')
        p.add_argument('--stop-at', type=float, help='or stop it when the 5-hour limit reaches this percentage, if sooner')
        p.add_argument('--expect', action='append', default=[], help='a file the job makes, from its folder: said when made')
        p.add_argument('--forbid', action='append', default=[], help='a word (a tool) that stops the job if a call holds it')

    p = sub.add_parser('watch', help="hold a Codex window's job to its limits (send starts this by itself)")
    p.add_argument('name')
    settings(p)
    p.add_argument('--over-cap', action='store_true', help="watch again after a stop at the cap: only with Jacob's word")
    p.add_argument('--here', action='store_true', help='run it in this shell instead of in the background')
    p = sub.add_parser('unwatch')
    p.add_argument('name')
    p = sub.add_parser('send')
    p.add_argument('name')
    p.add_argument('text', nargs='?', help='the prompt; - reads it from stdin')
    p.add_argument('--file')
    p.add_argument('--no-enter', action='store_true')
    settings(p)
    p = sub.add_parser('key')
    p.add_argument('name')
    p.add_argument('keys', nargs='+')
    p = sub.add_parser('read')
    p.add_argument('name')
    p.add_argument('--lines', type=int, default=0)
    p.add_argument('--all', action='store_true', help='the scrollback too')
    p = sub.add_parser('wait')
    p.add_argument('name')
    p.add_argument('--quiet', type=float, default=8.0)
    p.add_argument('--timeout', type=float, default=1800.0)
    p.add_argument('--until')
    p.add_argument('--lines', type=int, default=60)
    p = sub.add_parser('close')
    p.add_argument('name')
    # The agent's own arguments, after "--", taken out first: argparse drops them when an option such as --cwd comes
    # before the "--" (open codex --cwd DIR -- -a on-request said "unrecognized arguments", 2026-12-15).
    argv = list(sys.argv[1:] if argv is None else argv)
    extra = []
    if argv[:1] == ['open'] and '--' in argv:
        cut = argv.index('--')
        argv, extra = argv[:cut], argv[cut + 1:]
    a = parser.parse_args(argv)
    a.extra = extra
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
    try:
        if a.do == 'open':
            print(json.dumps(open_agent(a.agent, a.name, a.cwd, a.kind or 'window', a.extra)))
        elif a.do == 'ls':
            for w in windows():
                watched, record = load(watch_path(w['name'])), load(record_path(w['name']))
                if record.get('id') == w['id'] and same_job(watched, record):
                    w['watch'] = (f"{watched.get('points', 0):g} of {watched.get('cap', 0):g} points"
                                  + ('' if alive(watched) else ', ended'))
                print(json.dumps(w, ensure_ascii=False))
        elif a.do == 'watch':
            if a.here:
                return Watch(a.name, CAP_POINTS if a.cap is None else a.cap, a.expect, a.forbid, a.over_cap,
                             stop_at=a.stop_at).run()
            print(watch_by_hand(a.name, {'cap': a.cap, 'stop_at': a.stop_at, 'expect': a.expect,
                                         'forbid': a.forbid}, a.over_cap))
        elif a.do == 'unwatch':
            print(unwatch(a.name))
        elif a.do == 'send':
            if a.file:
                text = Path(a.file).read_text(encoding='utf-8')
            elif a.text == '-':
                text = sys.stdin.read()
            else:
                text = a.text or ''
            log, started = send(a.name, text.rstrip('\n'), enter=not a.no_enter,
                                given={'cap': a.cap, 'stop_at': a.stop_at, 'expect': a.expect, 'forbid': a.forbid})
            if started:
                print(f'watch: {started}')
            print(f'sent to {a.name}{"" if a.no_enter else " and pressed Enter"}'
                  + (f' (its log: {Path(log).name})' if log else ''))
        elif a.do == 'key':
            started = key(a.name, a.keys)
            if started:
                print(f'watch: {started}')
            print(f'pressed {" ".join(a.keys)} in {a.name}')
        elif a.do == 'read':
            print(tail(screen(a.name, a.all), a.lines))
        elif a.do == 'wait':
            how, text, said = wait(a.name, a.quiet, a.timeout, a.until)
            print(f'[{a.name}: {how}{cost_note(a.name)}]')
            for line in said:
                print(f'  watch: {line}')
            print(tail(text, a.lines))
        elif a.do == 'close':
            rc('close-window', '--match', match_of(a.name))
            print(f'closed {a.name}')
    except PilotError as exc:
        print(f'pilot: {exc}', file=sys.stderr)
        return 1
    except subprocess.TimeoutExpired:
        print('pilot: kitty did not answer (is the window waiting for you to allow remote control?)', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
