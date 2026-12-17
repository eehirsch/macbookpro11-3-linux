"""Fast S3 on the confirmed managed MacBook boot. Never request a sleep."""
import os
from pathlib import Path
import signal
import stat
import sys
import time

LIB = Path('/usr/local/lib/mbp113-managed')
sys.path.insert(0, str(LIB))
import observe
import trial

CPU = Path('/sys/devices/system/cpu')
POWER = Path('/sys/power')
MARK = Path('/run/mbp113-fast-wake.restore')
WAKE = Path('/sys/devices/platform/PNP0C0D:00/power/wakeup')
stop_requested = False


def need(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def read(path):
    return path.read_text().strip()


def online(i):
    return CPU / f'cpu{i}' / 'online'


def check_cpus():
    need(all(read(CPU / key) == '0-7' for key in ('present', 'possible', 'online'))
         and all(read(online(i)) == '1' for i in range(1, 8)), 'Expected all eight CPUs online')


def check_machine():
    trial.verify_args(read(Path('/proc/cmdline')).split())
    need(os.uname().release == trial.KERNEL and
         read(Path('/sys/class/dmi/id/product_name')) == 'MacBookPro11,3' and
         read(Path('/sys/class/dmi/id/board_name')) == 'Mac-2BD1B31983FE1663',
         'Unexpected machine or kernel')
    need(not os.path.lexists('/run/mbp113-managed-return.requested') and
         trial.ATTEMPT.is_file() and trial.OK.is_file(), 'Unconfirmed panel')
    need((trial.IG/'driver').resolve(strict=True) == Path('/sys/bus/pci/drivers/i915')
         and read(Path('/sys/module/mbp113_gmux/parameters/panel_ready')) == 'Y',
         'Expected managed Intel panel')
    trial.check_managed()
    trial.check_order()


def check_policy():
    need(read(POWER/'mem_sleep').split() == ['[s2idle]', 'deep'] and
         '[none]' in read(POWER/'pm_test').split() and read(POWER/'pm_trace') == '0'
         and read(POWER/'sync_on_suspend') == '1' and read(WAKE) == 'enabled',
         'Unexpected sleep settings or lid wake disabled')


def check():
    check_machine()
    check_policy()
    check_cpus()
    need(not os.path.lexists(MARK), 'Unfinished fast wake cleanup')


def restore():
    # /run is reset at boot. Only touch CPUs if this hook recorded all of them
    # online before changing anything. A failed cleanup keeps the marker.
    if not os.path.lexists(MARK):
        return
    info = MARK.lstat()
    need(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid() and
         not info.st_mode & 0o077 and info.st_nlink == 1, 'Unexpected recovery marker')
    start = time.monotonic()
    for attempt in range(3):
        errors = []
        try:
            if '[s2idle]' not in read(POWER/'mem_sleep').split():
                (POWER/'mem_sleep').write_text('s2idle\n')
        except OSError as error:
            errors.append(str(error))
        # Retry every CPU independently even when restoring the mode failed.
        for i in range(1, 8):
            try:
                if read(online(i)) == '0':
                    online(i).write_text('1\n')
            except OSError as error:
                errors.append(str(error))
        try:
            check_cpus()
            need('[s2idle]' in read(POWER/'mem_sleep').split(), 's2idle not restored')
        except (OSError, RuntimeError) as error:
            errors.append(str(error))
        if not errors:
            MARK.unlink()
            print(f'Fast wake restored CPUs 0-7 and s2idle in {time.monotonic()-start:.3f}s')
            return
        time.sleep(.15)
    raise RuntimeError('Fast wake cleanup failed: ' + ', '.join(errors))


def prepare():
    # systemd serializes starts of systemd-suspend.service. Refuse a new
    # transition if the previous attempt could not be cleaned up.
    restore()
    try:
        with observe.exclusive():
            check()
            start = time.monotonic()
            MARK.touch(mode=0o600, exist_ok=False)
            for i in range(7, 0, -1):
                need(not stop_requested and time.monotonic()-start < 4, 'Preparation interrupted')
                online(i).write_text('0\n')
                need(read(online(i)) == '0', f'CPU{i} failed to go offline')
            need(read(CPU/'online') == '0', 'Expected only CPU0')
            check_policy()
            (POWER/'mem_sleep').write_text('deep\n')
            need('[deep]' in read(POWER/'mem_sleep').split() and
                 not stop_requested and time.monotonic()-start < 4, 'Failed to prepare deep sleep')
            print(f'Fast wake prepared deep sleep on CPU0 in {time.monotonic()-start:.3f}s')
    except (OSError, RuntimeError) as error:
        restore()
        need(not stop_requested and '[s2idle]' in read(POWER/'mem_sleep').split(),
             f'Cannot ensure safe light sleep: {error}')
        print(f'Fast wake skipped, leaving light sleep selected: {error}', file=sys.stderr)


def cancel(*_):
    global stop_requested
    stop_requested = True


def main():
    need(os.geteuid() == 0 and Path(__file__).resolve() == LIB / 'suspend.py',
         'Expected the installed system hook')
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP, signal.SIGQUIT):
        signal.signal(sig, cancel)
    if sys.argv[1:] == ['check']:
        with observe.exclusive():
            check()
        print('Managed Intel fast wake preflight passed. No settings changed.')
    elif sys.argv[1:] == ['prepare']:
        prepare()
    elif sys.argv[1:] == ['restore']:
        restore()
    else:
        sys.exit('Expected check, prepare or restore')


if __name__ == '__main__':
    main()
