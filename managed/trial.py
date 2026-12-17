"""Run exclusively in the post-unlock pre-login Intel test target."""
from pathlib import Path
import hashlib
import os
import re
import subprocess
import sys
import time

HERE = Path('/usr/local/lib/mbp113-managed')
KERNEL = '7.3.6-17-omarchy'
PCI = Path('/sys/bus/pci/devices')
IG = PCI/'0000:00:02.0'
DG = PCI/'0000:01:00.0'
RUN = Path('/run')
CARDS = RUN/'mbp113-intel.cards'
OK = RUN/'mbp113-direct.ok'
ATTEMPT = RUN/'mbp113-direct.attempted'
TIMER = 'mbp113-managed-return.timer'
# Private SHA-256 of the intended internal panel's EDID. See README.md.
PANEL_SHA = None


def require_panel_pin():
    need(isinstance(PANEL_SHA, str) and re.fullmatch('[a-f0-9]{64}', PANEL_SHA),
         'A private panel fingerprint is required before the boot experiment')


def need(test, reason):
    if not test:
        raise RuntimeError(reason)

def read(path):
    return path.read_text().strip()

def call(*args):
    return subprocess.check_output(args, timeout=5, text=True).strip()

def verify_args(args):
    required = {'mbp113.direct=1', 'mbp113.managed=1', 'systemd.unit=mbp113-managed.target',
                'modprobe.blacklist=i915,nouveau', 'module_blacklist=apple_gmux',
                'plymouth.enable=0'}
    options = [a for a in args if a.startswith(('mbp113.', 'systemd.unit=', 'module_blacklist=',
               'modprobe.blacklist=', 'systemd.wants=', 'plymouth.enable=', 'i915.', 'nouveau.', 'nomodeset'))]
    need(sorted(options) == sorted(required), 'not the isolated managed GPU test')

def prelogin():
    need(not any((RUN/'systemd/sessions').glob('*')), 'session exists')
    for unit in ('greetd.service','systemd-user-sessions.service','getty@tty1.service'):
        need(call('/usr/bin/systemctl','show','--value','-p','ActiveState',unit) == 'inactive', unit)
    need(not OK.exists() and not (RUN/'mbp113-managed-return.requested').exists(), 'test finished')
    need(call('/usr/bin/systemctl','is-active',TIMER) == 'active','safety timer unavailable')
    kind, usec = call('/usr/bin/busctl','--system','get-property','org.freedesktop.systemd1',
                      '/org/freedesktop/systemd1/unit/mbp113_2dmanaged_2dreturn_2etimer',
                      'org.freedesktop.systemd1.Timer','NextElapseUSecMonotonic').split()
    need(kind=='t','invalid timer type')
    deadline = int(usec)
    left = (deadline-time.monotonic_ns()//1000)/1e6
    print('Seconds remaining on timer',round(left,1))
    need(6 < left <= 92, 'timer too close to expiry or invalid')
    return left

def hardware():
    dmi = Path('/sys/class/dmi/id')
    need(os.geteuid()==0 and os.uname().release==KERNEL and
         read(dmi/'product_name')=='MacBookPro11,3' and read(dmi/'board_name')=='Mac-2BD1B31983FE1663',
         'model, kernel or user mismatch')
    for d, values in ((IG,['0x8086','0x0d26','0x106b','0x012f','0']),
                      (DG,['0x10de','0x0fe9','0x106b','0x0130','1'])):
        need([read(d/f) for f in ('vendor','device','subsystem_vendor','subsystem_device','boot_vga')]==values,
             'unexpected PCI hardware or boot display')
        need(not (d/'driver').exists() and read(d/'power_state')=='D0','GPU already bound or asleep')
    need(not any((Path('/sys/module')/m).exists() for m in ('i915','nouveau','apple_gmux','mbp113_gmux')),
         'display driver loaded early')
    need(read(Path('/proc/acpi/button/lid/LID0/state')).split()[-1]=='open','open the lid')
    need(not CARDS.exists() and not (RUN/'mbp113-panel.attempted').exists(), 'other trial')
    need(Path('/dev/tty1').is_char_device() and read(Path('/sys/class/tty/tty0/active'))=='tty1',
         'expected an active VT1')
    print('Firmware framebuffer',read(Path('/proc/fb')))

def panel(active=True, managed=False):
    need((IG/'driver').resolve()==Path('/sys/bus/pci/drivers/i915') and
         ((DG/'driver').resolve()==Path('/sys/bus/pci/drivers/nouveau') if managed else
          not (DG/'driver').exists()),
         'unexpected driver')
    cards = [c for c in (IG/'drm').glob('card*') if re.fullmatch(r'card[0-9]+',c.name)]
    need(len(cards)==1,'no unique Intel DRM card')
    card = Path('/dev/dri')/cards[0].name
    need(card.is_char_device() and (Path('/sys/class/drm')/card.name/'device').resolve()==IG.resolve(),
         'unexpected Intel node')
    need(any((Path('/dev/dri')/p.name).is_char_device() for p in (IG/'drm').glob('renderD*')),
         'missing Intel renderer')
    for _ in range(24):
        panels = list(cards[0].glob(card.name+'-eDP-*'))
        if len(panels)==1:
            p = panels[0]
            fields = [read(p/f) for f in ('status','enabled','dpms')]
            modes = read(p/'modes').splitlines()
            edid = hashlib.sha256((p/'edid').read_bytes()).hexdigest()
            print('Intel', p.name, fields, 'modes', modes[:4])
            visible = fields==['connected','enabled','On']
            if (fields[0]=='connected' and (visible or not active) and '2880x1800' in modes and edid==PANEL_SHA):
                return card
        time.sleep(.2)
    raise RuntimeError('Intel panel not active with expected EDID and native mode')

FB = Path('/sys/class/graphics')
DRM = Path('/sys/class/drm')
NV = Path('/sys/module/nouveau')

def before_nouveau():
    child = (DG/'simple-framebuffer.0').resolve(strict=True)
    need(not NV.exists() and not (DG/'driver').exists() and
         (FB/'fb0/device').resolve(strict=True) == child and
         (DRM/'card0/device').resolve(strict=True) == child and
         (child/'driver/module').resolve(strict=True) == Path('/sys/module/simpledrm') and
         read(FB/'fb0/name')=='simpledrmdrmfb' and read(FB/'fb1/name')=='i915drmfb',
         'unexpected firmware framebuffer or early NVIDIA driver')

def check_managed():
    need((DG/'driver').resolve(strict=True)==Path('/sys/bus/pci/drivers/nouveau') and
         read(NV/'parameters/modeset')=='2' and read(NV/'parameters/runpm')=='0',
         'Nouveau is not in the expected headless mode')
    cards = [p for p in (DG/'drm').glob('card*') if re.fullmatch('card[0-9]+',p.name)]
    need(len(cards)==1 and not list(cards[0].glob(cards[0].name+'-*')),
         'expected one NVIDIA device without display connectors')
    need(not (DG/'simple-framebuffer.0/driver').exists() and
         [read(f/'name') for f in FB.glob('fb[0-9]*')]==['i915drmfb'],
         'firmware display still bound or Intel console missing')
    print('Headless Nouveau confirmed on', cards[0].name, 'Intel is the only framebuffer')

def manage_after_map(card):
    need(prelogin()>68 and panel()==card,'expected active Intel console before late probe')
    before_nouveau()
    print('Loading headless Nouveau for system suspend and resume')
    subprocess.run(['/usr/bin/modprobe','--first-time','nouveau','modeset=2','runpm=0'],
                   check=True,timeout=9)
    subprocess.run(['/usr/bin/udevadm','settle','--timeout=5'],check=True,timeout=6)
    check_managed()
    need(panel(managed=True)==card and prelogin()>66,'late probe took too long or display changed')

def check_order():
    need(read(Path('/sys/module/mbp113_gmux/srcversion')) == 'B9E0CE5AEB8EC65A9B8A3CA',
         'wrong GMUX build')
    gmux = Path('/sys/bus/pnp/devices/00:00').resolve(strict=True)
    links = [link for link in IG.glob('supplier:*') if link.is_symlink() and
             (link/'supplier').resolve() == gmux and (link/'consumer').resolve() == IG.resolve(strict=True)]
    need(len(links) == 1, 'missing panel PM link')
    print('GMUX to Intel sleep ordering confirmed', links[0].resolve())

def select_sleep():
    mode = Path('/sys/power/mem_sleep')
    need('s2idle' in read(mode) and '[none]' in read(Path('/sys/power/pm_test')),
         'expected s2idle support with no diagnostic test armed')
    mode.write_text('s2idle\n')
    selected = read(mode)
    need('[s2idle]' in selected, 'could not select suspend-to-idle')
    print('Intel managed GPU test selected', selected)

def main():
    require_panel_pin()
    verify_args(read(Path('/proc/cmdline')).split())
    need(Path(__file__).resolve()==HERE/'trial.py','wrong installation')
    need(prelogin()>60, 'too late to begin')
    ATTEMPT.touch(exist_ok=False)
    sys.path.insert(0,str(HERE))
    from confirm import confirm
    subprocess.run(['/usr/bin/modprobe','video'],check=True,timeout=5)
    hardware()
    print('Routing internal panel before the first i915 load')
    subprocess.run(['/usr/bin/insmod',str(HERE/'mbp113_gmux.ko'),'direct=1'],check=True,timeout=8)
    need(read(Path('/sys/module/mbp113_gmux/parameters/panel_ready'))=='Y','GMUX route not confirmed')
    need(not (IG/'driver').exists() and not (DG/'driver').exists(),'driver race')
    check_order()
    subprocess.run(['/usr/bin/modprobe','i915'],check=True,timeout=12)
    subprocess.run(['/usr/bin/udevadm','settle','--timeout=6'],check=True,timeout=7)
    card = panel(active=False)
    for _ in range(20):
        if any((fb/'device').resolve() in (IG.resolve(), (IG/'drm'/card.name).resolve())
               and (Path('/dev')/fb.name).is_char_device()
               for fb in Path('/sys/class/graphics').glob('fb[0-9]*')):
            break
        time.sleep(.15)
    print('Intel framebuffer',read(Path('/proc/fb')))
    need(prelogin()>66, 'too little time to confirm')
    need(confirm(card,manage_after_map),'screen not confirmed, leaving safety timer armed')
    check_managed()
    need(panel(managed=True)==card,'display changed')
    check_order()
    select_sleep()
    prelogin()
    with CARDS.open('x') as f:
        f.write(str(card)+'\n')
        os.fchmod(f.fileno(),0o644)
    # Login waits for this oneshot (Before=). A failed enqueue must not
    # disarm the watchdog. Its ConditionPathExists skips confirmed boots.
    subprocess.run(['/usr/bin/systemctl','--no-block','start','graphical.target'],check=True,timeout=3)
    OK.touch(exist_ok=False)
    print('Intel confirmed on',card,'Allowing login. Safety reboot disarmed.')

if __name__=='__main__':
    main()
