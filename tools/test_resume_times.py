"""Synthetic journal records only. No hardware or systemd required."""
import contextlib
import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import resume_times as rt


def event(message, timestamp):
    return {'MESSAGE': message, '_SOURCE_MONOTONIC_TIMESTAMP': str(timestamp),
            '__MONOTONIC_TIMESTAMP': '999999999'}


def deep():
    return [event('PM: suspend entry (deep)', 1),
            event('ACPI: PM: Low-level resume complete', 1000000),
            event('ACPI: PM: Waking up from system sleep state S3', 3000000),
            event('PM: suspend exit', 3500000)]


class TimingTests(unittest.TestCase):
    def test_kernel_clock_and_cpu_details(self):
        events = deep()
        events[2:2] = [event('Enabling non-boot CPUs ...', 1100000),
                       event('smpboot: Booting Node 0 Processor 2 APIC 0x4', 1200000),
                       event('CPU2 is up', 1600000)]
        result = rt.report(next(rt.cycles(events)))
        self.assertIn('PM exit 2.500 s', result)
        self.assertIn('online message 0.500 s', result)
        self.assertIn('CPU2 0.400 s', result)

    def test_post_exit_cpu_messages_excluded(self):
        events = deep() + [event('CPU7 is up', 4100000)]
        self.assertNotIn('CPU', rt.report(next(rt.cycles(events))))

    def test_no_pairing_across_attempts(self):
        events = deep()[:2] + [event('PM: suspend entry (s2idle)', None)] + deep()[2:] + deep()
        first, second = rt.cycles(events)
        self.assertIn('Incomplete', rt.report(first))
        self.assertIn('2.500 s', rt.report(second))

    def test_no_fallback_to_journal_arrival_time(self):
        for value in [None, 'unknown', '5000000']:
            events = deep()
            events[1]['_SOURCE_MONOTONIC_TIMESTAMP'] = value
            self.assertIn('Incomplete', rt.report(next(rt.cycles(events))))

    def test_missing_confirmation_or_exit(self):
        for index in [1, 2, 3]:
            events = deep()
            del events[index]
            self.assertIn('Incomplete', rt.report(next(rt.cycles(events))))

    def test_light_sleep_excluded(self):
        self.assertEqual(list(rt.cycles([event('PM: suspend entry (s2idle)', 1)] + deep()[1:])), [])

    @patch.object(rt.subprocess, 'check_output')
    def test_previous_boot_summary(self, query):
        events = deep() + [event('unrelated message', 4000000)]
        query.return_value = '\n'.join(map(json.dumps, events))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(rt.main(['-1']), 0)
        self.assertIn('--boot=-1', query.call_args.args[0])
        self.assertEqual(out.getvalue(), 'Deep attempt 1\nLow-level resume to PM exit 2.500 s\n')

    @patch.object(rt.subprocess, 'check_output', side_effect=FileNotFoundError)
    def test_journal_unavailable(self, query):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(rt.main([]), 1)


if __name__ == '__main__':
    unittest.main()
