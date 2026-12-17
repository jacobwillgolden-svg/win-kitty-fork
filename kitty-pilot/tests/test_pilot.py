"""kitty-pilot's watch, its log finding, send's guard and wait's endings, with kitty and Codex faked (2026-12-17). The
watch send starts runs in a thread here, and once as the process of its own it is for real (Detached).

    python test_pilot.py            (pilot.py from ../claude-skill, or the path in PILOT_PY)
"""

import datetime
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
PILOT = Path(os.environ.get('PILOT_PY') or HERE.parent / 'claude-skill' / 'pilot.py')
spec = importlib.util.spec_from_file_location('pilot', PILOT)
pilot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pilot)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class FakeCodex:
    """One conversation's session log, as Codex writes it."""

    def __init__(self, sessions, folder):
        self.sessions, self.folder, self.path = sessions, folder, None
        self.n = 0

    def start(self):
        day = self.sessions / time.strftime('%Y/%m/%d')
        day.mkdir(parents=True, exist_ok=True)
        self.path = day / f"rollout-{time.strftime('%Y-%m-%dT%H-%M-%S')}-{uuid.uuid4()}.jsonl"
        self.write({'type': 'session_meta', 'payload': {'id': str(uuid.uuid4()), 'cwd': str(self.folder)}})
        return str(self.path)

    def write(self, row):
        stamp = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')
        with open(self.path, 'a', encoding='utf-8') as file:
            file.write(json.dumps({'timestamp': stamp, **row}) + '\n')

    def event(self, kind, **fields):
        self.write({'type': 'event_msg', 'payload': {'type': kind, **fields}})

    def turn(self, turn='t1'):
        self.event('task_started', turn_id=turn)

    def call(self, used, sent=20000, record=True):
        self.n += 1
        if record:
            self.write({'type': 'token_usage_record', 'payload': {'response_id': f'resp-{self.n}',
                                                                  'usage': {'input_tokens': sent}}})
        self.event('token_count', info={'last_token_usage': {'input_tokens': sent, 'n': self.n}},
                   rate_limits={'primary': {'used_percent': used, 'window_minutes': 300, 'resets_at': time.time() + 9000},
                                'secondary': {'used_percent': 8.0, 'window_minutes': 10080}})

    def tool(self, name, arguments='{}'):
        self.write({'type': 'response_item', 'payload': {'type': 'function_call', 'name': name, 'arguments': arguments}})

    def done(self, message='Made it.', turn='t1'):
        self.event('task_complete', turn_id=turn, last_agent_message=message)

    def aborted(self, turn='t1'):
        self.event('turn_aborted', turn_id=turn, reason='interrupted')


class FakeProcess:
    def __init__(self):
        self.pid, self.code = os.getpid(), None

    def poll(self):
        return self.code

    def kill(self):
        self.code = -9


class Pilot(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix='pilot-test-'))
        self.folder = self.root / 'job'
        self.folder.mkdir()
        self.saved = {name: getattr(pilot, name) for name in ('STATE', 'CODEX_SESSIONS', 'windows', 'key', 'screen',
                                                              'rc', 'ASKING_STILL_S', 'ENTER_AFTER_S', 'spawn',
                                                              'WATCH_COMMAND', 'LOG_APPEARS_S')}
        pilot.STATE = self.root / 'state'
        pilot.CODEX_SESSIONS = self.root / 'codex' / 'sessions'
        pilot.ASKING_STILL_S = 0.1
        pilot.ENTER_AFTER_S = 0.0
        pilot.LOG_APPEARS_S = 0.3  # a test whose Codex starts a log starts it as Enter goes
        pilot._FOLDERS.clear()
        self.listed = [{'name': 'codex-1', 'id': 7, 'agent': 'codex.cmd', 'cwd': str(self.folder)},
                       {'name': 'grok-1', 'id': 8, 'agent': 'grok', 'cwd': str(self.folder)}]
        self.pressed, self.typed, self.on_enter = [], [], None
        self.screen_text = 'Working (3s • esc to interrupt)'
        pilot.windows = lambda: [dict(w) for w in self.listed]
        pilot.key = lambda name, keys: self.pressed.append((name, list(keys)))
        pilot.screen = lambda name, all_lines=False: self.screen_text
        pilot.rc = self.fake_rc
        pilot.spawn = self.fake_spawn
        self.threads = []
        self.opened = time.time() - 5
        pilot.save(pilot.record_path('codex-1'), {'name': 'codex-1', 'id': 7, 'agent': 'codex', 'cwd': str(self.folder),
                                                  'opened_at': self.opened})
        self.codex = FakeCodex(pilot.CODEX_SESSIONS, self.folder)
        self.clock = Clock()

    def tearDown(self):
        for name, thread in self.threads:  # the watches send started: ended before what they use goes
            if thread.is_alive():
                pilot.unwatch_path(name).write_text('', encoding='utf-8')
                thread.join(5)
        for name, value in self.saved.items():
            setattr(pilot, name, value)
        shutil.rmtree(self.root, ignore_errors=True)

    def fake_spawn(self, args):
        """A watch as send starts one, in a thread of this test: the real one is a process of its own (Detached)."""
        name, given, over_cap = args[1], {'cap': pilot.CAP_POINTS, 'stop_at': None, 'expect': [], 'forbid': []}, False
        for arg in args[3:]:
            if arg == '--over-cap':
                over_cap = True
                continue
            flag, value = arg[2:].split('=', 1)
            key = flag.replace('-', '_')
            if key in ('cap', 'stop_at'):
                given[key] = float(value)
            else:
                given[key].append(value)
        process, out = FakeProcess(), io.StringIO()
        watch = pilot.Watch(name, given['cap'], given['expect'], given['forbid'], over_cap, out=out,
                            stop_at=given['stop_at'])

        def run():
            try:
                process.code = watch.run(every=0.02)
            except pilot.PilotError as exc:
                (pilot.STATE / f'{name}.watch.err').write_text(f'pilot: {exc}', encoding='utf-8')
                process.code = 1

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        self.threads.append((name, thread))
        return process

    def until(self, check, wait_s=8.0):
        deadline = time.monotonic() + wait_s
        while not check():
            if time.monotonic() >= deadline:
                self.fail('it never came')
            time.sleep(0.02)

    def tally(self):
        return pilot.load(pilot.watch_path('codex-1'))

    def fake_rc(self, *args, data=None, check=True):
        if args[0] == 'send-text':
            self.typed.append(data)
            if data == b'\r' and self.on_enter:
                self.on_enter()
        return ''

    def watch(self, **options):
        out = io.StringIO()
        w = pilot.Watch('codex-1', out=out, clock=self.clock, **options)
        w.begin()
        return w, out

    def said(self, out):
        return out.getvalue()

    def sent(self):
        """As send leaves it: the prompt's time in the window's record."""
        record = pilot.load(pilot.record_path('codex-1'))
        record['sent_at'] = time.time()
        pilot.save(pilot.record_path('codex-1'), record)
        time.sleep(0.01)


class FindLog(Pilot):
    def test_the_log_made_in_its_folder_after_its_prompt_is_its_own(self):
        self.sent()
        log = self.codex.start()
        self.assertEqual(pilot.find_log(pilot.load(pilot.record_path('codex-1'))), log)

    def test_another_folders_log_and_another_windows_are_not(self):
        self.sent()
        elsewhere = FakeCodex(pilot.CODEX_SESSIONS, self.root)
        elsewhere.start()
        theirs = FakeCodex(pilot.CODEX_SESSIONS, self.folder).start()
        pilot.save(pilot.record_path('codex-2'), {'name': 'codex-2', 'id': 9, 'agent': 'codex', 'log': theirs})
        self.assertIsNone(pilot.find_log(pilot.load(pilot.record_path('codex-1'))))
        mine = self.codex.start()
        self.assertEqual(pilot.find_log(pilot.load(pilot.record_path('codex-1'))), mine)

    def test_after_new_the_newer_conversation_is_followed(self):
        self.sent()
        first = self.codex.start()
        record = pilot.load(pilot.record_path('codex-1'))
        record['log'] = first
        pilot.save(pilot.record_path('codex-1'), record)
        time.sleep(0.4)
        self.sent()
        self.assertEqual(pilot.find_log(pilot.load(pilot.record_path('codex-1'))), first)  # the same one, continued
        second = FakeCodex(pilot.CODEX_SESSIONS, self.folder).start()
        self.assertEqual(pilot.find_log(pilot.load(pilot.record_path('codex-1'))), second)

    def test_two_new_logs_in_one_folder_are_told_apart_only_by_the_one_bound(self):
        self.sent()
        mine = self.codex.start()
        FakeCodex(pilot.CODEX_SESSIONS, self.folder).start()
        record = pilot.load(pilot.record_path('codex-1'))
        self.assertIsNone(pilot.find_log(record))
        record['log'] = mine
        self.assertEqual(pilot.find_log(record), mine)


class Send(Pilot):
    def alive_watch(self, **fields):
        pilot.save(pilot.watch_path('codex-1'), {'id': 7, 'opened_at': self.opened, 'beat': time.time(),
                                                 'at': time.time(), 'ended': None, 'cap': 10, **fields})

    def test_a_prompt_to_codex_starts_its_watch(self):
        log, started = pilot.send('codex-1', 'paint it')
        self.assertIn('watching, cap 10 points', started)
        self.assertEqual(self.typed, [b'paint it', b'\r'])
        self.assertTrue(pilot.alive(self.tally()))

    def test_a_running_watch_is_kept(self):
        pilot.send('codex-1', 'paint it')
        log, again = pilot.send('codex-1', 'and its frame')
        self.assertEqual(again, '')
        self.assertEqual(len(self.threads), 1)

    def test_a_watch_that_stopped_beating_is_started_again_with_its_jobs_points_and_settings(self):
        self.alive_watch(beat=time.time() - 60, at=time.time() - 60, points=4.0, calls=9, used=55.0,
                         forbid=['image_gen'])
        log, started = pilot.send('codex-1', 'go on')
        self.assertIn('watching again, cap 10 points, 4 of them spent in this job before', started)
        watched = self.tally()
        self.assertEqual((watched['points'], watched['calls'], watched['forbid']), (4.0, 9, ['image_gen']))

    def test_another_windows_job_is_not_carried_on(self):
        self.alive_watch(beat=0, ended='its window is closed', opened_at=self.opened - 3600, points=8.0, capped=True)
        log, started = pilot.send('codex-1', 'paint it')  # the same window number, in kitty's last run
        self.assertIn('watching, cap 10 points:', started)
        self.assertEqual(self.tally()['points'], 0)

    def test_after_a_stop_at_the_cap_going_on_is_his_to_allow(self):
        self.alive_watch(beat=0, ended='capped', capped=True, points=10.5)
        with self.assertRaisesRegex(pilot.PilotError, "^codex-1 was stopped at its cap of 10 points: going past a cap "
                                                      "is Jacob's"):
            pilot.send('codex-1', 'go on')
        with self.assertRaisesRegex(pilot.PilotError, '^codex-1 was stopped at its cap'):
            self.saved['key']('codex-1', ['enter'])  # Enter would send what's typed there
        self.assertEqual(self.typed, [])
        self.assertEqual(self.threads, [])  # held before any watch is started, not by one that won't start
        self.assertIn('watching, cap 5 points:', pilot.watch_by_hand('codex-1', {'cap': 5}, over_cap=True))
        log, started = pilot.send('codex-1', 'go on')
        self.assertEqual(started, '')
        self.assertEqual(self.typed, [b'go on', b'\r'])

    def test_a_stop_under_way_holds_the_prompt(self):
        self.alive_watch(stopped={'why': '7 waits in a row', 'capped': False, 'wall': time.time()})
        with self.assertRaisesRegex(pilot.PilotError, r"stopping its turn \(7 waits in a row\): pilot.py wait codex-1"):
            pilot.send('codex-1', 'go on')
        self.assertEqual(self.typed, [])

    def test_settings_given_start_it_and_new_ones_start_it_again_with_its_points(self):
        self.on_enter = lambda: self.codex.start() if self.codex.path is None else None
        log, started = pilot.send('codex-1', 'paint it', given={'cap': 20, 'forbid': ['Image_Gen']})
        self.assertIn('watching, cap 20 points', started)
        self.codex.turn()
        self.codex.call(51)
        self.codex.call(54)
        self.until(lambda: self.tally().get('points') == 3)
        log, started = pilot.send('codex-1', 'and its frame', given={'forbid': ['web_search']})
        self.assertIn('watching again, cap 20 points, 3 of them spent in this job before', started)
        self.assertEqual(self.tally()['forbid'], ['image_gen', 'web_search'])
        self.assertEqual(len(self.threads), 2)

    def test_enter_pressed_in_a_codex_window_starts_its_watch(self):
        pilot.send('codex-1', 'half a prompt', enter=False)
        self.assertEqual(self.threads, [])
        self.assertIn('watching, cap 10 points', self.saved['key']('codex-1', ['enter']))

    def test_a_watch_that_cannot_start_holds_the_prompt_and_says_why(self):
        def refused(args):
            pilot.STATE.mkdir(parents=True, exist_ok=True)
            (pilot.STATE / 'codex-1.watch.err').write_text('pilot: no pilot window named codex-1', encoding='utf-8')
            process = FakeProcess()
            process.code = 1
            return process
        pilot.spawn = refused
        with self.assertRaisesRegex(pilot.PilotError, 'its watch could not start: no pilot window named codex-1'):
            pilot.send('codex-1', 'paint it')
        self.assertEqual(self.typed, [])

    def test_grok_needs_no_watch(self):
        log, started = pilot.send('grok-1', 'look at it', given={'cap': 5})
        self.assertEqual(self.typed, [b'look at it', b'\r'])
        self.assertIn("grok-1 isn't Codex", started)
        self.assertEqual(self.threads, [])

    def test_a_watched_prompt_goes_and_finds_its_log(self):
        made = []
        self.on_enter = lambda: made.append(self.codex.start())
        log, started = pilot.send('codex-1', 'paint it')
        self.assertEqual(self.typed, [b'paint it', b'\r'])
        self.assertEqual(log, made[0])
        record = pilot.load(pilot.record_path('codex-1'))
        self.assertEqual(record['log'], made[0])
        self.assertLessEqual(record['sent_at'], time.time())

    def test_typing_without_enter_starts_nothing(self):
        pilot.send('codex-1', 'half a prompt', enter=False)
        self.assertEqual(self.typed, [b'half a prompt'])
        self.assertEqual(self.threads, [])


class WatchTests(Pilot):
    def started(self, used=51.0, **options):
        w, out = self.watch(**options)
        self.sent()
        self.codex.start()
        self.codex.turn()
        self.codex.call(used)
        self.assertTrue(w.look())
        return w, out

    def test_the_cap_presses_escape_once_and_the_turn_ends_capped(self):
        w, out = self.started(cap=10)
        self.codex.call(55)
        self.codex.call(58)
        self.assertTrue(w.look())
        self.assertEqual(self.pressed, [])
        self.codex.call(61)
        self.codex.call(62)  # a call already under way when escape went
        self.assertTrue(w.look())
        self.assertEqual(self.pressed, [('codex-1', ['escape'])])
        self.assertIn('STOPPING codex-1: 10 of its 10 points spent; escape pressed', self.said(out))
        self.codex.aborted()
        self.assertFalse(w.look())
        watched = pilot.load(pilot.watch_path('codex-1'))
        self.assertTrue(watched['capped'])
        self.assertFalse(pilot.alive(watched))
        self.assertEqual(self.pressed, [('codex-1', ['escape'])])
        how, text, said = pilot.wait('codex-1', every=0.01, timeout=5)
        self.assertEqual(how, 'capped')
        self.assertTrue(any('STOPPING' in line for line in said))

    def test_a_forbidden_tool_stops_it_without_capping(self):
        w, out = self.started(forbid=['image_gen'])
        self.codex.tool('exec', 'text(await tools.image_gen({prompt: "a rope"}))')
        w.look()
        self.assertEqual(self.pressed, [('codex-1', ['escape'])])
        self.assertIn('it reached for "image_gen", which this job may not use', self.said(out))
        self.codex.aborted()
        self.assertFalse(w.look())
        self.assertFalse(pilot.load(pilot.watch_path('codex-1'))['capped'])
        self.assertEqual(pilot.wait('codex-1', every=0.01, timeout=5)[0], 'stopped')

    def test_waits_in_a_row_warn_at_four_and_stop_at_seven(self):
        w, out = self.started()
        for n in range(4):
            self.codex.tool('wait', '{"cell_id": "7"}')
        w.look()
        self.assertIn('4 waits in a row', self.said(out))
        self.assertEqual(self.pressed, [])
        self.codex.tool('exec', 'x')  # work between them starts the count again
        for n in range(6):
            self.codex.tool('wait')
        w.look()
        self.assertEqual(self.pressed, [])
        self.codex.tool('wait')
        w.look()
        self.assertEqual(self.pressed, [('codex-1', ['escape'])])
        self.assertIn('7 waits in a row', self.said(out))

    def test_a_quiet_log_in_an_open_turn_warns_once(self):
        w, out = self.started()
        self.clock.now += 419
        w.look()
        self.assertNotIn('nothing new in its log', self.said(out))
        self.clock.now += 2
        w.look()
        w.look()
        self.assertEqual(self.said(out).count('nothing new in its log for 7 minutes'), 1)

    def test_work_without_readings_of_the_limit_warns(self):
        w, out = self.watch()
        self.sent()
        self.codex.start()
        self.codex.turn()
        w.look()
        self.clock.now += 100
        self.codex.tool('exec', 'x')
        w.look()
        self.clock.now += 81
        w.look()
        self.assertIn("no reading of the limit in 3 minutes of work: Codex's log may have changed", self.said(out))

    def test_a_percentage_given_as_points_is_refused_and_stop_at_stops_there(self):
        with self.assertRaisesRegex(pilot.PilotError, 'a cap of 70 points is most of the 5-hour limit.*--stop-at'):
            self.watch(cap=70)
        w, out = self.started(used=55, cap=10, stop_at=60)
        self.codex.call(59)
        w.look()
        self.assertEqual(self.pressed, [])
        self.codex.call(60)
        w.look()
        self.assertEqual(self.pressed, [('codex-1', ['escape'])])
        self.assertIn('the 5-hour limit reached 60%, its stop', self.said(out))
        self.codex.aborted()
        self.assertFalse(w.look())
        self.assertEqual(pilot.wait('codex-1', every=0.01, timeout=5)[0], 'capped')

    def test_a_reset_of_the_limits_window_counts_on(self):
        w, out = self.started(used=96)
        self.codex.call(99)
        self.codex.call(3)
        w.look()
        self.assertEqual(w.spend.points, 6)

    def test_points_count_from_the_reading_before_the_job(self):
        earlier = FakeCodex(pilot.CODEX_SESSIONS, self.root)
        earlier.start()
        earlier.turn()
        earlier.call(47)
        w, out = self.watch(cap=10)
        self.assertIn('the 5-hour limit is at 47% now, so it stops by 57%', self.said(out))
        self.sent()
        self.codex.start()
        self.codex.turn()
        self.codex.call(49)
        w.look()
        self.assertEqual(w.spend.points, 2)

    def test_files_made_are_said_once(self):
        w, out = self.started(expect=['out/drop.mp4'])
        (self.folder / 'out').mkdir()
        (self.folder / 'out' / 'drop.mp4').write_bytes(b'x')
        w.look()
        w.look()
        self.assertEqual(self.said(out).count('made out/drop.mp4'), 1)

    def test_a_closed_window_ends_the_watch(self):
        w, out = self.started()
        self.listed = [w for w in self.listed if w['name'] != 'codex-1']
        self.clock.now += 31
        self.assertFalse(w.look())
        self.assertIn('its window is closed', self.said(out))
        self.assertFalse(pilot.alive(pilot.load(pilot.watch_path('codex-1'))))

    def test_unwatch_ends_it(self):
        w, out = self.started()
        pilot.unwatch_path('codex-1').write_text('')
        self.assertFalse(w.look())
        self.assertIn('unwatched: 0 of 10 points, 1 calls', self.said(out))
        self.assertFalse(pilot.unwatch_path('codex-1').exists())

    def test_one_watch_at_a_time_and_after_a_cap_only_with_over_cap(self):
        w, out = self.started(cap=2)
        with self.assertRaisesRegex(pilot.PilotError, 'a watch is running on codex-1 already'):
            self.watch()
        self.codex.call(53)
        w.look()
        self.codex.aborted()
        self.assertFalse(w.look())
        with self.assertRaisesRegex(pilot.PilotError, "stopped at its cap of 2 points: going past a cap is Jacob's"):
            self.watch()
        again, out = self.watch(cap=3, over_cap=True)
        self.assertIn('watching, cap 3 points', self.said(out))

    def test_an_escape_that_doesnt_take_is_pressed_again_then_left_to_the_parent(self):
        w, out = self.started(cap=2)
        self.codex.call(53)
        w.look()
        self.clock.now += 21
        w.look()
        self.assertEqual(len(self.pressed), 2)
        self.clock.now += 20
        self.assertFalse(w.look())
        self.assertIn('escape did not end its turn: look at its window', self.said(out))

    def test_what_codex_tells_its_user_is_a_warning(self):
        w, out = self.started()
        self.codex.tool('send_message_to_user_async', json.dumps({'message': 'Both paintings timed out.'}))
        w.look()
        self.assertIn('Codex says: Both paintings timed out.', self.said(out))
        how, text, said = pilot.wait('codex-1', every=0.01, timeout=5)
        self.assertEqual(how, 'warned')
        self.assertTrue(any('Codex says: Both paintings timed out.' in line for line in said))

    def test_half_the_cap_is_a_warning_and_every_two_points_a_note(self):
        w, out = self.started(cap=10)
        self.codex.call(53)
        w.look()
        self.assertIn('2 of 10 points, 2 calls, the limit at 53%, the last sent 20,000 tokens', self.said(out))
        self.codex.call(56)
        w.look()
        self.assertIn('half its cap spent: 5 of 10 points', self.said(out))
        self.assertEqual(self.pressed, [])

    def test_a_conversation_begun_before_the_watch_is_read_from_its_end(self):
        self.sent()
        log = self.codex.start()
        self.codex.turn()
        for n in range(8):
            self.codex.tool('wait')
        self.codex.call(51)
        record = pilot.load(pilot.record_path('codex-1'))
        record['log'] = log
        pilot.save(pilot.record_path('codex-1'), record)
        time.sleep(0.4)
        w, out = self.watch()
        w.look()
        self.assertIn('from its end', self.said(out))
        self.assertEqual(self.pressed, [])  # its earlier waits were before the watch
        self.assertIsNotNone(w.turn)  # the turn still open there is the job's
        self.codex.call(53)
        w.look()
        self.assertEqual(w.spend.points, 2)

    def test_calls_are_counted_once_each(self):
        w, out = self.started()
        self.codex.call(51)
        self.codex.event('token_count', info={'last_token_usage': {'input_tokens': 20000, 'n': self.codex.n}},
                         rate_limits={'primary': {'used_percent': 51, 'window_minutes': 300}})  # Codex repeats one
        w.look()
        self.assertEqual(w.calls, 2)
        self.codex.write({'type': 'token_usage_record', 'payload': {'response_id': f'resp-{self.codex.n}',
                                                                    'usage': {'input_tokens': 20000}}})  # one written twice
        w.look()
        self.assertEqual(w.calls, 2)

    def test_a_codex_without_usage_records_counts_its_usage_events(self):
        w, out = self.watch()
        self.sent()
        self.codex.start()
        self.codex.turn()
        self.codex.call(51, record=False)
        self.codex.call(51, record=False)
        self.codex.event('token_count', info={'last_token_usage': {'input_tokens': 20000, 'n': self.codex.n}},
                         rate_limits={'primary': {'used_percent': 51, 'window_minutes': 300}})
        w.look()
        self.assertEqual(w.calls, 2)

    def test_a_watch_started_again_soon_counts_what_codex_spent_between(self):
        pilot.save(pilot.watch_path('codex-1'), {'id': 7, 'opened_at': self.opened, 'beat': 0, 'at': time.time() - 60,
                                                 'ended': 'unwatched', 'cap': 10, 'points': 4.0, 'used': 55.0,
                                                 'calls': 5})
        earlier = FakeCodex(pilot.CODEX_SESSIONS, self.root)
        earlier.start()
        earlier.turn()
        earlier.call(58)  # spent while nothing watched
        w, out = self.watch()
        self.assertIn('watching again, cap 10 points, 4 of them spent in this job before: the 5-hour limit is at 58% '
                      'now, so it stops by 61%', self.said(out))
        self.sent()
        self.codex.start()
        self.codex.turn()
        self.codex.call(59)
        w.look()
        self.assertEqual(w.spend.points, 8)

    def test_one_started_again_long_after_counts_from_now(self):
        pilot.save(pilot.watch_path('codex-1'), {'id': 7, 'opened_at': self.opened, 'beat': 0, 'at': time.time() - 7200,
                                                 'ended': 'unwatched', 'cap': 10, 'points': 4.0, 'used': 55.0})
        earlier = FakeCodex(pilot.CODEX_SESSIONS, self.root)
        earlier.start()
        earlier.turn()
        earlier.call(58)
        w, out = self.watch()
        self.assertIn('so it stops by 64%', self.said(out))

    def test_nothing_for_hours_ends_it_but_never_in_an_open_turn(self):
        w, out = self.started()
        self.clock.now += pilot.IDLE_END_S + 1
        self.assertTrue(w.look())  # a turn is open: quiet, but never over
        self.codex.done()
        w.look()
        self.clock.now += pilot.IDLE_END_S - 1
        self.assertTrue(w.look())
        self.clock.now += 2
        self.assertFalse(w.look())
        self.assertIn('nothing to watch for 3 hours: the next prompt to it starts a watch again', self.said(out))

    def test_kitty_gone_ends_it(self):
        w, out = self.started()

        def closed():
            raise pilot.PilotError('kitty is closed')
        pilot.windows = closed
        looks = []
        for n in range(pilot.KITTY_GONE_LOOKS):
            self.clock.now += pilot.WINDOW_EVERY_S + 1
            looks.append(w.look())
        self.assertEqual(looks, [True] * (pilot.KITTY_GONE_LOOKS - 1) + [False])
        self.assertIn('kitty is not answering (kitty is closed)', self.said(out))
        self.assertIn('kitty has not answered for 5 minutes: the watch ends', self.said(out))

    def test_a_turn_over_is_said_with_its_cost(self):
        w, out = self.started()
        self.codex.call(54)
        self.codex.done('Completed the final render.')
        self.assertTrue(w.look())  # the job may go on: the watch stays
        self.assertIn('done: this turn 3 points, 2 calls, 0 min; 3 of 10 points, 2 calls. Codex: Completed the final '
                      'render.', self.said(out))


CHILD = """import importlib.util, json, os, sys
spec = importlib.util.spec_from_file_location('pilot', os.environ['PILOT_TEST_PY'])
pilot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pilot)
pilot.windows = lambda: json.loads(open(os.environ['PILOT_TEST_WINDOWS'], encoding='utf-8').read())
def key(name, keys):
    with open(os.environ['PILOT_TEST_PRESSED'], 'a', encoding='utf-8') as file:
        file.write(json.dumps([name, keys]) + '\\n')
pilot.key = key
pilot.LOOK_EVERY_S, pilot.WINDOW_EVERY_S, pilot.BEAT_S = 0.05, 0.3, 0.2
sys.exit(pilot.main(sys.argv[1:]))
"""


class Detached(Pilot):
    """send's watch as it runs for real: a process of its own, started by send, outliving it (kitty faked in it)."""

    def setUp(self):
        super().setUp()
        child = self.root / 'watch_child.py'
        child.write_text(CHILD, encoding='utf-8')
        self.windows_file, self.pressed_file = self.root / 'windows.json', self.root / 'pressed.jsonl'
        self.windows_file.write_text(json.dumps(self.listed), encoding='utf-8')
        names = ('PILOT_TEST_PY', 'PILOT_TEST_WINDOWS', 'PILOT_TEST_PRESSED', 'KITTY_PILOT_STATE', 'CODEX_HOME')
        self.env = {name: os.environ.get(name) for name in names}
        os.environ.update({'PILOT_TEST_PY': str(PILOT), 'PILOT_TEST_WINDOWS': str(self.windows_file),
                           'PILOT_TEST_PRESSED': str(self.pressed_file), 'KITTY_PILOT_STATE': str(pilot.STATE),
                           'CODEX_HOME': str(pilot.CODEX_SESSIONS.parent)})
        pilot.WATCH_COMMAND = [sys.executable, str(child)]
        self.processes = []
        pilot.spawn = self.real_spawn

    def real_spawn(self, args):
        process = self.saved['spawn'](args)
        self.processes.append(process)
        return process

    def tearDown(self):
        for process in self.processes:
            if process.poll() is None:
                pilot.unwatch_path('codex-1').write_text('', encoding='utf-8')
                try:
                    process.wait(5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(5)
        for name, value in self.env.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        super().tearDown()

    def test_send_starts_a_watch_of_its_own_that_stops_the_job_at_its_cap(self):
        self.on_enter = lambda: self.codex.start()
        log, started = pilot.send('codex-1', 'paint it')
        self.assertIn('watching, cap 10 points', started)
        watched = self.tally()
        self.assertTrue(pilot.alive(watched))
        self.assertEqual(watched['pid'], self.processes[0].pid)  # its own process, not this one
        self.assertNotEqual(watched['pid'], os.getpid())
        self.codex.turn()
        for used in (51, 55, 58, 61):
            self.codex.call(used)
        self.until(lambda: self.pressed_file.exists() and '"escape"' in self.pressed_file.read_text(encoding='utf-8'))
        self.codex.aborted()
        self.until(lambda: self.tally().get('ended'))
        self.assertEqual(pilot.wait('codex-1', every=0.01, timeout=5)[0], 'capped')
        self.assertEqual(self.processes[0].wait(5), 3)
        with self.assertRaisesRegex(pilot.PilotError, 'stopped at its cap of 10 points'):
            pilot.send('codex-1', 'go on')

    def test_one_that_cannot_start_says_why(self):
        self.windows_file.write_text(json.dumps([w for w in self.listed if w['name'] != 'codex-1']), encoding='utf-8')
        with self.assertRaisesRegex(pilot.PilotError, 'its watch could not start: no pilot window named codex-1'):
            pilot.send('codex-1', 'paint it')
        self.assertEqual(self.typed, [])


class WaitTests(Pilot):
    def test_done_comes_from_the_log_with_the_watchs_tally(self):
        w, out = self.watch()
        self.sent()
        self.codex.start()
        self.codex.turn()
        self.codex.call(51)
        self.codex.call(53)
        self.codex.done('Saved scripts/flipbook_lift.py.')
        w.look()
        how, text, said = pilot.wait('codex-1', every=0.01, timeout=5)
        self.assertEqual(how, 'done')
        self.assertTrue(any(line.endswith('Codex: Saved scripts/flipbook_lift.py.') for line in said))
        self.assertEqual(pilot.cost_note('codex-1'), ', 2 of 10 points, 2 calls')

    def test_an_interruption_the_watch_didnt_make_is_interrupted(self):
        self.sent()
        self.codex.start()
        self.codex.turn()
        self.codex.aborted()
        how, text, said = pilot.wait('codex-1', every=0.01, timeout=5)
        self.assertEqual(how, 'interrupted')
        self.assertEqual(pilot.cost_note('codex-1'), ', no watch')

    def test_a_turn_before_the_prompt_is_not_its_end(self):
        self.sent()
        self.codex.start()
        self.codex.turn('t1')
        self.codex.done(turn='t1')
        time.sleep(0.7)
        self.sent()  # the next prompt: its turn hasn't begun yet
        self.screen_text = 'Ready.'
        how, text, said = pilot.wait('codex-1', quiet=0.3, every=0.01, timeout=5)
        self.assertEqual(how, 'idle')  # never the last turn's done

    def test_a_question_on_screen_is_still_asking(self):
        self.sent()
        self.codex.start()
        self.codex.turn()
        self.screen_text = 'Would you like to run the following command?\n  Press enter to confirm or esc to cancel'
        self.assertEqual(pilot.wait('codex-1', every=0.01, timeout=5)[0], 'asking')

    def test_grok_is_still_read_from_its_screen(self):
        self.screen_text = 'Done.'
        self.assertEqual(pilot.wait('grok-1', quiet=0.2, every=0.01, timeout=5)[0], 'idle')

    def test_each_watch_line_is_shown_once(self):
        w, out = self.watch()
        self.sent()
        self.codex.start()
        self.codex.turn()
        self.codex.tool('send_message_to_user_async', '{"message": "first"}')
        w.look()
        self.assertEqual(pilot.wait('codex-1', every=0.01, timeout=5)[0], 'warned')
        self.codex.call(51)
        self.codex.done()
        w.look()
        how, text, said = pilot.wait('codex-1', every=0.01, timeout=5)
        self.assertEqual(how, 'done')
        self.assertFalse(any('first' in line for line in said))


if __name__ == '__main__':
    unittest.main()
