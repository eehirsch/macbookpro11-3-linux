"""Offline suspend-hook tests. Only a temporary tree stands in for sysfs and /run."""
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from io import StringIO
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parents[1]
with patch.object(sys, 'path', [str(HERE), *sys.path]):
    # Import local dependencies first, even on a machine with an installed hook.
    import observe
    import trial
    import suspend as s


class TestSuspend(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.out = self.enterContext(redirect_stdout(StringIO()))
        self.err = self.enterContext(redirect_stderr(StringIO()))
        self.now = 0
        self.events = []
        self.fault = lambda p, v: False
        self.machine = Mock()
        self.enterContext(patch.multiple(s, CPU=self.root/'cpu', POWER=self.root/'power',
            MARK=self.root/'marker', WAKE=self.root/'wake', stop_requested=False,
            check_machine=self.machine))
        self.lock = self.enterContext(patch.object(observe, 'exclusive', side_effect=nullcontext))
        self.enterContext(patch.object(s.time, 'monotonic', lambda: self.now))
        self.sleep = self.enterContext(patch.object(s.time, 'sleep'))
        s.CPU.mkdir()
        s.POWER.mkdir()
        self.mode = s.POWER/'mem_sleep'
        self.save = Path.write_text
        for key in ('present', 'possible', 'online'):
            (s.CPU/key).write_text('0-7')
        for i in range(1, 8):
            s.online(i).parent.mkdir()
            s.online(i).write_text('1')
        self.mode.write_text('[s2idle] deep')
        (s.POWER/'pm_test').write_text('[none] core processors')
        (s.POWER/'pm_trace').write_text('0')
        (s.POWER/'sync_on_suspend').write_text('1')
        s.WAKE.write_text('enabled')
        # Reject any attempt to initiate sleep, modify CPU0 or write untracked state.
        self.enterContext(patch.object(Path, 'write_text', lambda p, v: self.write(p, v)))

    def write(self, path, value):
        self.assertTrue(s.MARK.is_file(), 'hardware write without restoration marker')
        self.assertIn(path, {self.mode, *(s.online(i) for i in range(1, 8))})
        self.events.append((path, value.strip()))
        if self.fault(path, value.strip()):
            return
        if path == self.mode:
            if value == 'deep\n':
                self.assertEqual(s.read(s.CPU/'online'), '0')
            self.save(path, {'deep\n': 's2idle [deep]', 's2idle\n': '[s2idle] deep'}[value])
        else:
            self.assertIn(value, ('0\n', '1\n'))
            self.save(path, value)
            n = sum(s.read(s.online(i)) == '1' for i in range(1, 8))
            self.save(s.CPU/'online', {0:'0', 7:'0-7'}.get(n, 'partial'))

    def assert_restored(self):
        s.check_cpus()
        self.assertEqual(s.read(self.mode), '[s2idle] deep')
        self.assertFalse(os.path.lexists(s.MARK))

    def fail_write(self, target, value, times):
        def fail(path, action):
            nonlocal times
            if path == target and action == value and times:
                times -= 1
                raise OSError('mock sysfs failure')
        self.fault = fail

    def test_check_only(self):
        s.check()
        self.machine.assert_called_once_with()
        self.assertFalse(self.events)
        self.assert_restored()

    def test_repeated_cycles_order_and_idempotent_post_hooks(self):
        for _ in range(3):
            self.events.clear()
            s.prepare()
            self.assertEqual(s.read(self.mode), 's2idle [deep]')
            self.assertEqual(s.MARK.stat().st_mode & 0o777, 0o600)
            self.assertEqual(s.read(s.CPU/'online'), '0')
            s.restore()
            s.restore()
            self.assert_restored()
            self.assertEqual(self.events, [(s.online(i),'0') for i in range(7,0,-1)]
                             + [(self.mode,'deep'), (self.mode,'s2idle')]
                             + [(s.online(i),'1') for i in range(1,8)])
        self.assertEqual(self.lock.call_count, 3)

    def test_unconfirmed_machine_or_busy_observer(self):
        self.machine.side_effect = RuntimeError('unconfirmed')
        s.prepare()
        self.lock.side_effect = BlockingIOError('busy')
        s.prepare()
        self.assert_restored()
        self.assertFalse(self.events)
        self.assertIn('unconfirmed', self.err.getvalue())
        self.assertIn('busy', self.err.getvalue())

    def test_policy_guard(self):
        for path, invalid in ((s.POWER/'pm_trace', '1'), (s.POWER/'pm_test', 'none [core]'),
                              (s.POWER/'sync_on_suspend', '0'), (s.WAKE, 'disabled'),
                              (self.mode, '[s2idle]'), (s.CPU/'present','0-3'),
                              (s.CPU/'possible','0-9'), (s.CPU/'online','0,2-7'),
                              (s.online(4),'0')):
            with self.subTest(path=path):
                original = s.read(path)
                self.save(path, invalid)
                s.prepare()
                self.assertFalse(self.events)
                self.assertFalse(s.MARK.exists())
                self.assertEqual(s.read(path), invalid)
                self.save(path, original)

    def test_unknown_or_already_deep_mode_is_not_safe_fallback(self):
        self.save(self.mode, 's2idle [deep]')
        with self.assertRaises(RuntimeError):
            s.prepare()
        self.assertFalse(self.events)

    def test_restore_without_marker_leaves_prior_state_alone(self):
        self.save(s.online(7), '0')
        self.save(self.mode, 's2idle [deep]')
        s.restore()
        self.assertFalse(self.events)
        self.assertEqual(s.read(s.online(7)), '0')
        self.assertEqual(s.read(self.mode), 's2idle [deep]')

    def test_partial_cpu_offline_failure(self):
        for cpu in range(1, 8):
            with self.subTest(cpu=cpu):
                self.events.clear()
                self.fail_write(s.online(cpu), '0', 1)
                s.prepare()
                self.assert_restored()
                self.assertNotIn((self.mode, 'deep'), self.events)
                self.assertEqual([p for p, v in self.events if v == '1'],
                                 [s.online(i) for i in range(cpu+1,8)])

    def test_cpu_write_ignored(self):
        self.fault = lambda path, v: path == s.online(5) and v == '0'
        s.prepare()
        self.assert_restored()
        self.assertNotIn((self.mode, 'deep'), self.events)

    def test_deep_write_failure_and_ignored_write(self):
        self.fail_write(self.mode, 'deep', 1)
        s.prepare()
        self.assert_restored()
        self.fault = lambda p, v: p == self.mode and v == 'deep'
        s.prepare()
        self.assert_restored()

    def test_signal_during_offlining_or_deep_write(self):
        for path in (s.online(4), self.mode):
            with self.subTest(path=path), patch.object(s, 'stop_requested', False):
                def interrupt(p, v):
                    if p == path:
                        s.cancel()
                self.fault = interrupt
                with self.assertRaises(RuntimeError):
                    s.prepare()
                self.assert_restored()

    def test_timeout(self):
        def slow(p, v):
            if v == '0':
                self.now += 1
        self.fault = slow
        s.prepare()
        self.assertNotIn((self.mode,'deep'), self.events)
        self.assert_restored()

    def test_policy_changed_midway(self):
        def change(p, v):
            if p == s.online(1) and v == '0':
                self.save(s.WAKE, 'disabled')
        self.fault = change
        s.prepare()
        self.assertNotIn((self.mode, 'deep'), self.events)
        self.assert_restored()

    def test_restore_retries_but_does_not_skip_other_cpus(self):
        for target, value in ((self.mode, 's2idle'), (s.online(2), '1')):
            with self.subTest(target=target):
                s.prepare()
                self.events.clear()
                self.fail_write(target, value, 2)
                s.restore()
                self.assert_restored()
                attempts = [i for i, event in enumerate(self.events) if event == (target, value)]
                self.assertEqual(len(attempts), 3)
                self.assertLess(self.events.index((s.online(7), '1')), attempts[1])

    def test_exhausted_retries_leave_marker_and_block_next_sleep(self):
        s.prepare()
        self.fail_write(s.online(3), '1', 6)
        with self.assertRaises(RuntimeError):
            s.restore()
        self.assertTrue(s.MARK.exists())
        self.assertEqual(s.read(self.mode), '[s2idle] deep')
        self.assertEqual(s.read(s.online(3)), '0')
        self.assertEqual(s.read(s.online(7)), '1')
        self.events.clear()
        with self.assertRaises(RuntimeError):
            s.prepare()
        self.assertEqual(self.events, [(s.online(3), '1')]*3)
        self.assertTrue(s.MARK.exists())
        s.restore()
        self.assert_restored()

    def test_stale_marker_recovers_before_new_cycle(self):
        s.prepare()
        self.events.clear()
        s.prepare()
        self.assertEqual(self.events[0], (self.mode, 's2idle'))
        self.assertEqual(self.events[1:8], [(s.online(i), '1') for i in range(1,8)])
        self.assertEqual(self.events[-1], (self.mode, 'deep'))
        s.restore()
        self.assert_restored()

    def test_insecure_recovery_markers(self):
        other = self.root/'target'
        other.touch(mode=0o600)
        def unsafe():
            s.MARK.touch()
            s.MARK.chmod(0o644)
        for create in (unsafe, lambda: s.MARK.symlink_to(other), lambda: s.MARK.hardlink_to(other),
                       lambda: s.MARK.symlink_to(self.root/'missing')):
            with self.subTest(kind=create):
                create()
                with self.assertRaises(RuntimeError):
                    s.prepare()
                self.assertTrue(os.path.lexists(s.MARK))
                self.assertFalse(self.events)
                s.MARK.unlink()


if __name__ == '__main__':
    main()
