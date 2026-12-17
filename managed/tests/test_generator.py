"""Offline generator checks. No service is started or reloaded."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest


GENERATOR = Path(__file__).resolve().parents[1] / 'mbp113-fast-wake'
TOKENS = ('mbp113.direct=1', 'mbp113.managed=1', 'systemd.unit=mbp113-managed.target')
DROPIN = Path('systemd-suspend.service.d/05-mbp113-fast-wake.conf')
HELPER = '/usr/bin/python3 -IBu /usr/local/lib/mbp113-managed/suspend.py'


class GeneratorTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cmdline = self.root / 'cmdline'
        self.script = self.root / 'generator'
        source = GENERATOR.read_text()
        self.assertIn('/proc/cmdline', source)
        self.script.write_text(source.replace('/proc/cmdline', '"$TEST_CMDLINE"'))
        self.env = dict(PATH='/usr/bin', LC_ALL='C', TEST_CMDLINE=str(self.cmdline))

    def generate(self, cmdline, single=False):
        self.cmdline.write_text(cmdline + '\n')
        dest = self.root / f'fixture-{len(list(self.root.iterdir()))}'
        dirs = [dest / name for name in ('normal', 'early', 'late')]
        for directory in dirs:
            directory.mkdir(parents=True)
        subprocess.run(['/bin/sh',self.script, *(dirs[:1] if single else dirs)],
                       env=self.env, check=True, timeout=5)
        self.assertEqual(list(dirs[1].iterdir()) + list(dirs[2].iterdir()), [])
        return dirs[0]

    def test_managed_boot(self):
        for command in (' '.join(TOKENS), 'rw quiet ' + ' '.join(reversed(TOKENS)) + ' splash'):
            with self.subTest(command=command):
                directory = self.generate(command)
                self.assertEqual([p.relative_to(directory) for p in directory.rglob('*')
                                  if p.is_file()], [DROPIN])
                lines = (directory / DROPIN).read_text().splitlines()
                self.assertEqual([s for s in lines if s.startswith('[')], ['[Service]'])
                self.assertEqual([s for s in lines if s.startswith('Exec')], [
                    'ExecStartPre=' + HELPER + ' prepare',
                    'ExecStartPost=' + HELPER + ' restore',
                    'ExecStopPost=' + HELPER + ' restore',
                ])

    def test_other_boot_entries(self):
        for command in ('', 'quiet splash rw module_blacklist=i915 plymouth.enable=0',
                        'nomodeset', 'mbp113.direct=1 systemd.unit=mbp113-direct.target',
                        'mbp113.direct=1 mbp113.order=1 systemd.unit=mbp113-order.target'):
            with self.subTest(command=command):
                self.assertEqual(list(self.generate(command).iterdir()), [])

    def test_missing_or_inexact_token(self):
        for i, token in enumerate(TOKENS):
            for value in ('', 'x' + token, token + '0', 'other=' + token):
                command = ' '.join((*TOKENS[:i], value, *TOKENS[i+1:]))
                with self.subTest(command=command):
                    self.assertEqual(list(self.generate(command).iterdir()), [])


if __name__ == '__main__':
    unittest.main()
