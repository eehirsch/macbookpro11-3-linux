"""Offline tests. No command is launched and no system files are read."""
from contextlib import redirect_stdout
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from io import StringIO
from pathlib import Path
from subprocess import CompletedProcess, TimeoutExpired
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import patch

loader = SourceFileLoader('checker', str(Path(__file__).resolve().parent/'check-updates'))
c = module_from_spec(spec_from_loader('checker', loader))
loader.exec_module(c)


def result(status=0, output='', error=''):
    return CompletedProcess([], status, output, error)


class Preview(TestCase):
    def setUp(self):
        self.enterContext(patch.object(c.subprocess, 'run', side_effect=AssertionError('no live commands')))
        self.dbs = []
        self.sync = result(2)
        self.plan = result()
        self.migrate = result(1)
        self.enterContext(patch.object(c, 'run', side_effect=self.fake))
        self.local = self.enterContext(patch.object(c,'local_checks',return_value=[]))

    def fake(self, *cmd, env=None):
        if cmd == ('/usr/bin/omarchy-migrate','--pending'):
            return self.migrate
        if cmd == ('/usr/bin/checkupdates','--nocolor'):
            db = Path(env['CHECKUPDATES_DB'])
            self.assertTrue(db.is_dir())
            self.assertEqual(db.stat().st_mode & 0o777, 0o700)
            self.assertFalse(any(db.iterdir()))
            self.dbs.append(db)
            (db/'local').mkdir()
            (db/'sync').mkdir()
            (db/'sync/core.db').touch()
            return self.sync
        self.assertEqual(cmd,('/usr/bin/pacman','-Sup','--print-format','%n %v',
                              '--dbpath',str(self.dbs[-1]),'--logfile','/dev/null',
                              '--color','never','--noconfirm'))
        return self.plan

    def report(self,code,*args):
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(c.main(args),code)
        self.assertFalse(any(db.exists() for db in self.dbs))
        return out.getvalue()

    def test_clean_isolated_runs(self):
        for _ in range(2):
            self.assertIn('0 repository packages', self.report(0))
        self.assertNotEqual(*self.dbs)

    def test_apps(self):
        self.sync=result(0,'firefox 1 -> 2\n')
        self.plan=result(0,'firefox 2\nlibfoo 42\n')
        self.assertIn('Other apps and libraries  ·  2', self.report(0))
        self.assertIn('firefox, libfoo', self.report(0,'--all'))

    def test_changes_found_only_in_full_plan(self):
        self.plan=result(0,'linux-omarchy 2\nlimine 3\nmesa 4\nsystemd 6\n')
        output=self.report(2)
        for title,_ in c.RULES:
            self.assertIn(title,output)

    def test_missing_update(self):
        self.sync=result(0,'linux-omarchy 1 -> 2\n')
        self.assertIn('disagree',self.report(1))

    def test_failed_refresh(self):
        self.sync=result(1,'','Offline')
        output=self.report(1)
        self.assertIn('incomplete',output)
        self.assertNotIn('No changes flagged',output)

    def test_failed_plan(self):
        self.plan=result(1,'','error')
        self.assertIn('preview failed',self.report(1))

    def test_malformed_plan(self):
        self.plan=result(0,'words without version here\n')
        self.assertIn('unfamiliar format',self.report(1))

    def test_warning(self):
        self.plan=result(0,'','warning: missing provider')
        self.assertIn('missing provider',self.report(2))

    def test_migrations(self):
        self.migrate=result(0,'100.sh\n101.sh\n')
        self.assertIn('2 pending setup changes',self.report(2))
        self.migrate=result(1,'','unknown option')
        self.assertIn('Could not check',self.report(1))

    def test_local_and_remote_problems(self):
        self.local.return_value=['Kernel changed']
        self.sync=result(1)
        self.assertIn('Kernel changed',self.report(1))

    def test_timeout(self):
        with patch.object(c,'run',side_effect=TimeoutExpired('checkupdates', 2)):
            self.assertIn('incomplete',self.report(1))


class Local(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.multiple(c, ROOT=root, HOME=root/'home'))
        self.kernel = self.enterContext(patch.object(c.os,'uname',return_value=SimpleNamespace(release=c.TESTED)))
        files={
            'proc/cmdline':'mbp113.managed=1',
            'sys/class/dmi/id/product_name':'MacBookPro11,3',
            'etc/pacman.d/hooks/00-mbp113-kernel-guard.hook':Path(__file__).with_name('00-mbp113-kernel-guard.hook').read_text(),
            'etc/systemd/system/mbp113-managed.service':'mbp113-managed/trial.py',
            'etc/systemd/system/mbp113-managed.target':'mbp113-managed.service',
            'etc/systemd/system/mbp113-managed-return.timer':'OnActiveSec=90s',
            'etc/systemd/system/mbp113-managed-return.service':'mbp113-direct.ok',
            'etc/systemd/system-generators/mbp113-fast-wake':'suspend.py prepare',
            'home/.config/uwsm/env.d/90-mbp113-intel':'AQ_DRM_DEVICES',
            'run/systemd/generator/systemd-suspend.service.d/05-mbp113-fast-wake.conf':'suspend.py restore',
            'sys/module/mbp113_gmux/srcversion':'B9E0CE5AEB8EC65A9B8A3CA',
            'run/mbp113-direct.ok':'',
        }
        self.tree = root/'usr/lib/modules'/c.TESTED
        for path, data in files.items():
            file = root/path
            file.parent.mkdir(parents=True,exist_ok=True)
            file.write_text(data)
        for path in ('pkgbase','vmlinuz','modules.dep','updates/dkms/wl.ko.zst','updates/dkms/facetimehd.ko.zst',
                     'kernel/drivers/gpu/drm/i915/i915.ko.zst',
                     'kernel/drivers/gpu/drm/nouveau/nouveau.ko.zst'):
            file = self.tree/path
            file.parent.mkdir(parents=True,exist_ok=True)
            file.write_text('linux-omarchy')
        self.enterContext(redirect_stdout(StringIO()))

    def test_managed(self):
        self.assertEqual(c.local_checks(),[])
        (c.ROOT/'run/mbp113-direct.ok').unlink()
        self.assertTrue(c.local_checks())
        (c.ROOT/'proc/cmdline').write_text('module_blacklist=i915')
        self.assertEqual(c.local_checks(),[])

    def test_other_model(self):
        (c.ROOT/'sys/class/dmi/id/product_name').write_text('OtherModel')
        self.assertIn('MacBookPro11,3', c.local_checks()[0])

    def test_wrong_kernel(self):
        self.kernel.return_value.release='other'
        self.assertIn('differs',c.local_checks()[0])

    def test_guard_missing_or_modified(self):
        p = c.ROOT/'etc/pacman.d/hooks/00-mbp113-kernel-guard.hook'
        p.write_text(p.read_text().replace('AbortOnFail', ''))
        self.assertIn('safeguard',c.local_checks()[0])
        p.unlink()
        self.assertIn('safeguard',c.local_checks()[0])

    def test_missing_dkms_drivers(self):
        for drv in ('wl', 'facetimehd'):
            (self.tree/'updates/dkms'/(drv+'.ko.zst')).unlink()
            self.assertTrue(any(drv in issue for issue in c.local_checks()))

    def test_missing_drivers(self):
        (self.tree/'kernel/drivers/gpu/drm/i915/i915.ko.zst').unlink()
        self.assertIn('graphics driver',c.local_checks()[0])
        (self.tree/'modules.dep').unlink()
        self.assertIn('driver files',c.local_checks()[0])

    def test_missing_config(self):
        (c.HOME/'.config/uwsm/env.d/90-mbp113-intel').unlink()
        self.assertIn('90-mbp113-intel',c.local_checks()[0])


if __name__ == '__main__':
    main()
