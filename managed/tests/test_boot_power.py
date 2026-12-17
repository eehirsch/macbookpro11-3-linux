"""Offline checks of the managed boot's power-source independence and other guards."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import patch

with patch.object(sys, 'path', [str(Path(__file__).resolve().parents[1]), *sys.path]):
    import trial
    import verify

ADP = Path('/sys/class/power_supply/ADP1/online')
LID = Path('/proc/acpi/button/lid/LID0/state')
WAKE = Path('/sys/devices/platform/PNP0C0D:00/power/wakeup')
DMI = Path('/sys/class/dmi/id')
ACTIVE = Path('/sys/class/tty/tty0/active')


class BootPower(TestCase):
    def setUp(self):
        self.enterContext(redirect_stdout(StringIO()))
        self.files = {
            LID: 'state:      open', WAKE: 'enabled',
            DMI/'product_name': 'MacBookPro11,3', DMI/'board_name': 'Mac-2BD1B31983FE1663',
            ACTIVE: 'tty1', Path('/proc/fb'): '0 simpledrmdrmfb',
            Path('/sys/power/mem_sleep'): '[s2idle] deep',
            Path('/sys/power/pm_test'): '[none] core processors',
            Path('/proc/acpi/wakeup'): 'XHC1 S3 *enabled\nLID0 S3 *enabled platform:PNP0C0D:00',
        }
        keys = ('vendor', 'device', 'subsystem_vendor', 'subsystem_device', 'boot_vga', 'power_state')
        for gpu, values in ((trial.IG, ('0x8086','0x0d26','0x106b','0x012f','0','D0')),
                            (trial.DG, ('0x10de','0x0fe9','0x106b','0x0130','1','D0'))):
            self.files.update({gpu/k:v for k,v in zip(keys, values, strict=True)})
        self.nodes = set()
        self.reads = []
        self.uid = 0
        self.release = trial.KERNEL
        self.tty = True
        self.enterContext(patch.object(trial, 'os', SimpleNamespace(
            geteuid=lambda: self.uid, uname=lambda: SimpleNamespace(release=self.release))))
        self.enterContext(patch.object(Path, 'read_text', lambda path: self.read(path)))
        self.enterContext(patch.object(Path, 'exists', lambda p: p in self.files or p in self.nodes))
        self.enterContext(patch.object(Path, 'is_char_device', lambda p: self.tty and p == Path('/dev/tty1')))
        self.enterContext(patch.object(Path, 'write_text', side_effect=AssertionError('unexpected write')))
        self.enterContext(patch.object(trial.subprocess, 'run', side_effect=AssertionError('unexpected command')))

    def read(self, path):
        self.reads.append(path)
        if path not in self.files:
            raise FileNotFoundError(str(path))
        return self.files[path] + '\n'

    def check_supply(self, state):
        if state is not None:
            self.files[ADP] = state
        for check in (trial.hardware, verify.check_power):
            with self.subTest(check=check.__name__, state=state):
                self.reads.clear()
                check()
                self.assertNotIn(ADP, self.reads)
                self.assertIn(LID, self.reads)

    def test_on_magsafe(self):
        self.check_supply('1')

    def test_on_battery(self):
        self.check_supply('0')

    def test_no_adapter_status(self):
        self.check_supply(None)

    def test_closed_or_unknown_lid(self):
        for status in ('state: closed', 'state: unknown'):
            self.files[LID] = status
            for check in (trial.hardware, verify.check_power):
                with self.subTest(status=status, check=check.__name__), self.assertRaises(RuntimeError):
                    check()

    def test_platform_guards(self):
        self.uid = 1000
        with self.assertRaises(RuntimeError):
            trial.hardware()
        self.uid = 0
        self.release = 'unmatched'
        with self.assertRaises(RuntimeError):
            trial.hardware()
        self.release = trial.KERNEL
        for path in (DMI/'product_name', DMI/'board_name'):
            with self.subTest(path=path), patch.dict(self.files, {path:'wrong'}), self.assertRaises(RuntimeError):
                trial.hardware()

    def test_gpu_identity_and_power(self):
        for path in [p for p in self.files if p.parent in (trial.IG, trial.DG)]:
            with self.subTest(path=path), patch.dict(self.files, {path:'wrong'}), self.assertRaises(RuntimeError):
                trial.hardware()

    def test_conflicting_driver_or_trial(self):
        for path in (trial.IG/'driver', trial.DG/'driver', trial.CARDS, trial.RUN/'mbp113-panel.attempted',
                     *(Path('/sys/module')/m for m in ('i915','nouveau','apple_gmux','mbp113_gmux'))):
            self.nodes = {path}
            with self.subTest(path=path), self.assertRaises(RuntimeError):
                trial.hardware()

    def test_console_checks(self):
        with patch.dict(self.files, {ACTIVE:'tty2'}), self.assertRaises(RuntimeError):
            trial.hardware()
        self.tty = False
        with self.assertRaises(RuntimeError):
            trial.hardware()

    def test_policy_and_lid_wake(self):
        for path, state in ((WAKE,'disabled'), (Path('/proc/acpi/wakeup'),'LID0 S3 *disabled'),
                            (Path('/proc/acpi/wakeup'),'XHC1 S3 *enabled'),
                            (Path('/sys/power/mem_sleep'),'s2idle [deep]'),
                            (Path('/sys/power/pm_test'),'none [core] processors')):
            with self.subTest(path=path), patch.dict(self.files, {path:state}), self.assertRaises(RuntimeError):
                verify.check_power()


if __name__ == '__main__':
    main()
