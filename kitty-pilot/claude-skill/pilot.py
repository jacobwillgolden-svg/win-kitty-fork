"""kitty-pilot: the Claude in kitty's parent shell drives Grok Build and Codex in kitty windows of their own (2026-12-15).

    python pilot.py open grok|codex [--name NAME] [--cwd DIR] [--tab|--os-window] [-- AGENT ARGS...]
    python pilot.py ls
    python pilot.py send NAME "prompt"        types it (as a paste) and presses Enter; or --file F, or - for stdin;
                                             --no-enter to leave it typed
    python pilot.py key NAME KEY [KEY...]     enter, esc, ctrl+c, up, down, tab, y, n, 1, shift+tab ...
    python pilot.py read NAME [--lines N] [--all]
    python pilot.py wait NAME [--quiet S] [--timeout S] [--until REGEX] [--lines N]
    python pilot.py close NAME

Everything goes through kitty's remote control (kitten @) with the pilot's own password (~/.config/kitty/pilot-rc.pw),
which kitty lets reach only the windows this opened (pilot-rc-check.py there). Run it from a shell inside kitty:
kitty's address is in KITTY_LISTEN_ON there. Python stdlib only.
"""

import argparse
import hashlib
import json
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
    command = ' '.join([AGENTS[agent], *extra])
    args = ['launch', '--type', kind, '--keep-focus', '--var', f'jarvis_pilot={name}', '--cwd', str(Path(cwd or os.getcwd()).resolve()),
            '--window-title', f'{name} - {agent}', '--tab-title', name]
    parent = os.environ.get('KITTY_WINDOW_ID')
    if kind == 'window' and parent:
        args += ['--match', f'window_id:{parent}']  # beside the parent shell, in its tab
    args += [POWERSHELL, '-NoLogo', '-NoExit', '-Command', command]
    window_id = rc(*args).strip()
    return {'name': name, 'id': window_id, 'agent': agent, 'command': command}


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


def send(name, text, enter=True):
    match = match_of(name)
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


def key(name, keys):
    match = match_of(name)
    for one in keys:
        if one.lower() in ('enter', 'return'):
            rc('send-text', '--match', match, '--stdin', data=b'\r')
        else:
            rc('send-key', '--match', match, one)
        time.sleep(0.15)


def wait(name, quiet=8.0, timeout=1800.0, until=None, every=1.0, out=sys.stdout):
    """Till the window's screen has stood still for `quiet` s with nothing on it saying the agent works (or `until`
    shows, or a question waits for its answer: 'asking'): its screen then. A screen that never settles ends at
    `timeout`, said so."""
    pattern = re.compile(until, re.I | re.M) if until else None
    started = time.monotonic()
    last, still_since = None, time.monotonic()
    while True:
        now_text = screen(name)
        now = time.monotonic()
        if pattern and pattern.search(now_text):
            return 'matched', now_text
        digest = hashlib.sha1(now_text.encode('utf-8', 'replace')).hexdigest()
        if digest != last:
            last, still_since = digest, now
        elif now - still_since >= ASKING_STILL_S and ASKING.search(tail(now_text, ASKING_ROWS)):
            return 'asking', now_text
        elif now - still_since >= quiet and not BUSY.search(now_text):
            return 'idle', now_text
        if now - started >= timeout:
            return 'timeout', now_text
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
    p = sub.add_parser('send')
    p.add_argument('name')
    p.add_argument('text', nargs='?', help='the prompt; - reads it from stdin')
    p.add_argument('--file')
    p.add_argument('--no-enter', action='store_true')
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
                print(json.dumps(w, ensure_ascii=False))
        elif a.do == 'send':
            if a.file:
                text = Path(a.file).read_text(encoding='utf-8')
            elif a.text == '-':
                text = sys.stdin.read()
            else:
                text = a.text or ''
            send(a.name, text.rstrip('\n'), enter=not a.no_enter)
            print(f'sent to {a.name}{"" if a.no_enter else " and pressed Enter"}')
        elif a.do == 'key':
            key(a.name, a.keys)
            print(f'pressed {" ".join(a.keys)} in {a.name}')
        elif a.do == 'read':
            print(tail(screen(a.name, a.all), a.lines))
        elif a.do == 'wait':
            how, text = wait(a.name, a.quiet, a.timeout, a.until)
            print(f'[{a.name}: {how}]')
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
