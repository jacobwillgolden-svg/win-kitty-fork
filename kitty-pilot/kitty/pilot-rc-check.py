# Who the kitty-pilot password may reach (2026-12-15): the windows kitty-pilot itself opened to run Grok Build or
# Codex, and nothing else. kitty runs this inside itself for each request carrying that password (pilot-rc.conf):
# True lets it through, anything else refuses it.
#
# A window counts as the pilot's by the command kitty started it with (child.argv), which nothing running in it can
# change: user variables can be set by any program printing an escape code, so they only name windows here, never
# vouch for them. The pilot's command is always
#     powershell.exe -NoLogo -NoExit -Command <grok|codex.cmd> [plain arguments]
# so your own shells, and Claude's, can never be typed into, read or closed with this password.
#
# Allowed: launch (that command only, in a new window or tab, with no remote control, watcher, password, env or stdin
# of its own), and ls, get-text, send-text, send-key, focus-window and close-window, each matched to pilot windows only.

import re

POWERSHELL = 'c:/windows/system32/windowspowershell/v1.0/powershell.exe'
AGENT = re.compile(r'(?:grok|codex\.cmd)(?: [A-Za-z0-9_./:=,+-]+)*')
NAMED = re.compile(r'var:jarvis_pilot=\^[A-Za-z0-9_-]{1,40}\$')
ALL_PILOTS = 'var:jarvis_pilot'
TARGETED = {'ls', 'get-text', 'send-text', 'send-key', 'focus-window', 'close-window'}
LAUNCH_TYPES = {None, 'window', 'tab', 'os-window'}


def pilot_argv(argv):
    argv = [str(a) for a in (argv or [])]
    if len(argv) != 5:
        return False
    exe = argv[0].replace('\\', '/').lower()
    return (exe == POWERSHELL or exe == 'powershell.exe') and argv[1:4] == ['-NoLogo', '-NoExit', '-Command'] \
        and AGENT.fullmatch(argv[4]) is not None


def is_pilot_window(window):
    child = getattr(window, 'child', None)
    if child is None:
        return False
    return pilot_argv(getattr(child, 'unmodified_argv', None) or getattr(child, 'argv', None))


def falsy(value):
    return value in (None, False, '', [], (), 'none', 0)


def launch_ok(payload):
    if not pilot_argv(payload.get('args')):
        return False
    if payload.get('type') not in LAUNCH_TYPES:
        return False
    for key in ('allow_remote_control', 'remote_control_password', 'watcher', 'env', 'copy_env', 'copy_cmdline',
                'stdin_source', 'os_panel', 'add_to_session', 'hold'):
        if not falsy(payload.get(key)):
            return False
    names = [v for v in (payload.get('var') or []) if str(v).startswith('jarvis_pilot=')]
    return len(names) == 1 and re.fullmatch(r'jarvis_pilot=[A-Za-z0-9_-]{1,40}', names[0]) is not None


def targets_ok(cmd, payload):
    match = payload.get('match') or ''
    if payload.get('all') or payload.get('match_tab') or payload.get('exclude_active') or payload.get('self'):
        return False
    if payload.get('session_id'):  # send-text's interactive mode, which follows focus
        return False
    if not (NAMED.fullmatch(match) or (cmd == 'ls' and match == ALL_PILOTS)):
        return False
    from kitty.fast_data_types import get_boss
    boss = get_boss()
    windows = list(boss.match_windows(match, None))
    return all(is_pilot_window(w) for w in windows)


def is_cmd_allowed(pcmd, window, from_socket, extra_data):
    cmd = pcmd.get('cmd')
    payload = pcmd.get('payload') or {}
    if not isinstance(payload, dict):
        return False
    if cmd == 'launch':
        return launch_ok(payload)
    if cmd in TARGETED:
        return targets_ok(cmd, payload)
    return False
