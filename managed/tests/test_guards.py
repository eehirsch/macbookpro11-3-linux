"""Exercise the trusted marker, boot constraints and prompt with fake devices."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
with patch.object(sys, 'path', [str(BASE), *sys.path]):
    import confirm
    import observe
    import trial
    import verify


OPTIONS = ['mbp113.direct=1', 'mbp113.managed=1', 'systemd.unit=mbp113-managed.target',
           'modprobe.blacklist=i915,nouveau', 'module_blacklist=apple_gmux', 'plymouth.enable=0']


class Guards(TestCase):
    def test_missing_pin_stops_before_system_access(self):
        with patch.object(trial, 'read', side_effect=AssertionError('unexpected read')), \
                patch.object(trial.subprocess, 'run', side_effect=AssertionError('unexpected subprocess')), \
                patch.object(verify, 'check_boot', side_effect=AssertionError('unexpected check')):
            for invalid in (None, '', 'abc', 'g'*64):
                with self.subTest(value=invalid), patch.object(trial, 'PANEL_SHA', invalid), \
                        patch.object(verify, 'PANEL', invalid):
                    for operation in (trial.main, verify.main):
                        with self.assertRaisesRegex(RuntimeError, 'panel fingerprint'):
                            operation()

    def test_well_formed_pin(self):
        with patch.object(trial, 'PANEL_SHA', sha256(b'fictional display').hexdigest()):
            trial.require_panel_pin()

    def test_boottarget_options(self):
        trial.verify_args(['rw', 'quiet', *OPTIONS])
        for i, token in enumerate(OPTIONS):
            incomplete = OPTIONS[:i]+OPTIONS[i+1:]
            for args in (incomplete, OPTIONS+[token], incomplete+[token+'0']):
                with self.subTest(args=args), self.assertRaises(RuntimeError):
                    trial.verify_args(args)
        for token in ('nomodeset', 'mbp113.order=1', 'systemd.unit=graphical.target',
                      'nouveau.modeset=1', 'i915.modeset=0', 'systemd.wants=other.service'):
            with self.subTest(token=token), self.assertRaises(RuntimeError):
                trial.verify_args(OPTIONS+[token])

    def test_watchdog_units_and_matching_paths(self):
        def unit(name):
            data = (BASE/'units'/(name+'.example')).read_text().splitlines()
            for token in OPTIONS[:3]:
                self.assertIn('ConditionKernelCommandLine='+token, data)
            return data
        self.assertIn('Requires=basic.target '+trial.TIMER, unit('mbp113-managed.target'))
        self.assertIn('OnActiveSec=90s', unit(trial.TIMER))
        service = unit('mbp113-managed.service')
        self.assertIn('ExecStart=/usr/bin/python3 -I -B -u '+str(trial.HERE/'trial.py'), service)
        self.assertIn('TimeoutStartSec=83s', service)
        fallback = unit('mbp113-managed-return.service')
        self.assertIn('ConditionPathExists=!'+str(trial.OK), fallback)
        self.assertIn('ExecCondition=/usr/bin/test ! -e '+str(trial.OK), fallback)
        self.assertTrue(any('systemd/sessions/' in line for line in fallback))
        self.assertEqual(observe.OK, trial.OK)

    def test_watchdog_deadlines(self):
        def fake(*argv):
            if 'get-property' in argv:
                return f't {(seconds+10)*1_000_000}'
            return 'active' if 'is-active' in argv else 'inactive'
        with TemporaryDirectory() as tmp, patch.object(trial, 'RUN', Path(tmp)), \
                patch.object(trial,'OK',Path(tmp)/'ok'), patch.object(trial,'call',fake), \
                patch.object(trial.time,'monotonic_ns',return_value=10_000_000_000), \
                redirect_stdout(StringIO()):
            seconds = 85
            self.assertEqual(trial.prelogin(),85)
            for seconds in (6, 0, -5, 120):
                with self.subTest(seconds=seconds), self.assertRaises(RuntimeError):
                    trial.prelogin()

    def test_lock_is_exclusive_and_does_not_create_marker(self):
        with TemporaryDirectory() as tmp, patch.object(observe,'OK',Path(tmp)/'ok'), \
                patch.object(observe.os, 'fstat', return_value=SimpleNamespace(st_mode=0o100600, st_uid=0)):
            with self.assertRaises(FileNotFoundError), observe.exclusive():
                pass
            self.assertFalse(observe.OK.exists())
            observe.OK.touch(mode=0o600)
            with observe.exclusive(), self.assertRaises(BlockingIOError), observe.exclusive():
                pass
            with observe.exclusive():
                self.assertEqual(observe.OK.read_bytes(), b'')

    def test_lock_rejects_writable_or_non_root_marker(self):
        with TemporaryDirectory() as tmp, patch.object(observe, 'OK', Path(tmp)/'ok'):
            observe.OK.touch(mode=0o600)
            for mode, uid in ((0o100666, 0), (0o100600, 1000), (0o040700, 0)):
                info = SimpleNamespace(st_mode=mode, st_uid=uid)
                with patch.object(observe.os,'fstat',return_value=info), \
                        self.assertRaises(RuntimeError), observe.exclusive():
                    pass

    def test_visible_challenge_requires_exact_code(self):
        for sequence, expected in ((b'10\n',True),(b'100\n',False),(b'x10\n',False),
                                   (b'\n',False),(b'01\n10\r',True)):
            chars = [bytes([c]) for c in sequence] + [b'']
            with self.subTest(sequence=sequence), patch.object(confirm.secrets, 'randbelow', return_value=0), \
                    patch.object(confirm, '_active_text'), patch.object(confirm.termios, 'tcflush'), \
                    patch.object(confirm.os, 'get_terminal_size', return_value=(80, 24)), \
                    patch.object(confirm.os, 'write', side_effect=lambda fd,data:len(data)), \
                    patch.object(confirm.os, 'read', side_effect=chars), \
                    patch.object(confirm.select, 'select', return_value=([1], [], [])), \
                    patch.object(confirm.time, 'monotonic', return_value=0):
                self.assertEqual(confirm._challenge(1),expected)


if __name__ == '__main__':
    main()
