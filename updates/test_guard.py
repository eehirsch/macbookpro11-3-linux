"""Offline tests of the staged kernel guard. Never invoke a package manager."""
from pathlib import Path
import subprocess
import unittest


HERE = Path(__file__).resolve().parent
HOOK = HERE / '00-mbp113-kernel-guard.hook'
GUARD = HERE / 'kernel-guard'


def sections():
    """Read only the simple hook format in this directory, preserving duplicates."""
    data = {}
    for line in HOOK.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        if line.startswith('[') and line.endswith(']'):
            if line in data:
                raise ValueError('Duplicate hook section')
            section = data[line] = []
        else:
            key, _, value = line.partition('=')
            section.append((key.strip(), value.strip()))
    return data


def matches(transaction):
    # The format test requires a single literal package target, no globbing.
    trigger = sections()['[Trigger]']
    return any(('Operation', op) in trigger and ('Target', pkg) in trigger
               for op, pkg in transaction)


class KernelGuard(unittest.TestCase):
    def test_hook_format(self):
        hook = sections()
        self.assertEqual(list(hook), ['[Trigger]', '[Action]'])
        self.assertCountEqual(hook['[Trigger]'], [
            ('Type', 'Package'), ('Operation', 'Upgrade'), ('Operation', 'Remove'),
            ('Target', 'linux-omarchy'),
        ])
        action = hook['[Action]']
        self.assertCountEqual([k for k, _ in action],
                              ['Description', 'When', 'Exec', 'AbortOnFail'])
        self.assertIn(('When', 'PreTransaction'), action)
        self.assertIn(('AbortOnFail', ''), action)
        self.assertIn(('Exec', '/usr/local/lib/mbp113-managed/kernel-guard'), action)
        self.assertIn('updates/README.md', dict(action)['Description'])

    def test_app_and_other_packages_pass(self):
        for pkg in ('google-chrome', 'omarchy', 'linux', 'linux-lts',
                    'linux-omarchy-headers', 'linux-omarchy-xpadneo'):
            with self.subTest(package=pkg):
                self.assertFalse(matches([('Upgrade', pkg), ('Remove', pkg)]))
        self.assertFalse(matches([('Install', 'linux-omarchy')]))

    def test_kernel_change_matches_whole_transaction(self):
        for op in ('Upgrade', 'Remove'):
            with self.subTest(operation=op):
                kernel = (op, 'linux-omarchy')
                self.assertTrue(matches([kernel]))
                self.assertTrue(matches([('Upgrade', 'firefox'), kernel, ('Install', 'git')]))

    def test_staged_guard_aborts_with_recovery_instructions(self):
        # Execute the local helper only, never the absolute Exec path in the hook.
        result = subprocess.run([GUARD], cwd=HERE, env={'PATH': ''},
                                capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, '')
        self.assertIn('MacBook Intel', result.stderr)
        self.assertIn('updates/README.md', result.stderr)
        self.assertIn('stopped as a whole', result.stderr)
        self.assertNotIn('unresolvable package conflicts detected', result.stderr)
        self.assertNotIn('exists in filesystem', result.stderr)


if __name__ == '__main__':
    unittest.main()
