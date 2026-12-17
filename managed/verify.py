#!/usr/bin/python3 -I
"""Read-only checks after login. Exit 0 for a fresh trial, 3 after a sleep
attempt on an otherwise verified boot, or 1 if any check cannot be verified.
"""
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import time


IGPU = Path("/sys/bus/pci/devices/0000:00:02.0")
GMUX = Path("/sys/bus/pnp/devices/00:00")
MODULE = Path("/sys/module/mbp113_gmux")
VERSION = "B9E0CE5AEB8EC65A9B8A3CA"
# Keep private and match trial.PANEL_SHA. See README.md.
PANEL = None


def read(path):
    return Path(path).read_text().strip()


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def unit(name):
    props = "LoadState,ActiveState,SubState,Result,ExecMainStatus"
    output = subprocess.check_output(
        ["/usr/bin/systemctl", "--system", "--no-pager", "show", "-p", props, name],
        text=True, timeout=5,
    )
    state = dict(line.split("=", 1) for line in output.splitlines() if "=" in line)
    print(name, state)
    require(state.get("LoadState") == "loaded" and state.get("Result") == "success",
            f"{name} missing or unsuccessful")
    return state


def check_boot():
    expected = ("mbp113.direct=1", "mbp113.managed=1", "systemd.unit=mbp113-managed.target",
                "modprobe.blacklist=i915,nouveau", "module_blacklist=apple_gmux", "plymouth.enable=0")
    prefixes = ("mbp113.", "systemd.unit=", "modprobe.blacklist=", "module_blacklist=",
                "plymouth.enable=", "systemd.wants=", "i915.", "nouveau.", "nomodeset")
    options = [a for a in read("/proc/cmdline").split() if a.startswith(prefixes)]
    print("Kernel", os.uname().release, *options)
    require(sorted(options) == sorted(expected), "This is not the isolated Intel managed GPU boot")
    require(os.uname().release == "7.3.6-17-omarchy" and
            read("/sys/class/dmi/id/product_name") == "MacBookPro11,3", "Unexpected machine or kernel")
    for suffix in ("attempted", "ok"):
        marker = Path(f"/run/mbp113-direct.{suffix}")
        require(marker.is_file() and not marker.is_symlink(), f"Missing genuine {marker}")
    require(not os.path.lexists("/run/mbp113-managed-return.requested"), "Safety reboot requested")
    trial = unit("mbp113-managed.service")
    require((trial.get("ActiveState"), trial.get("SubState"), trial.get("ExecMainStatus")) ==
            ("active", "exited", "0"), "Pre-login trial did not complete successfully")
    timer = unit("mbp113-managed-return.timer")
    require(timer.get("ActiveState") in ("active", "inactive"), "Unexpected safety timer state")
    require(unit("mbp113-managed-return.service").get("ActiveState") == "inactive",
            "Safety reboot service is not inactive")
    # The timer can be waiting until 90s. The OK marker gates the reboot service.
    print("Panel confirmed. The OK marker blocks the pre-login safety reboot.")


def check_graphics():
    dg = Path("/sys/bus/pci/devices/0000:01:00.0")
    require((dg/"driver").resolve(strict=True).name=="nouveau" and
            not (dg/"simple-framebuffer.0/driver").exists() and
            re.fullmatch(r"\d+ i915drmfb",read("/proc/fb")),
            "Nouveau or Intel-only framebuffer check failed")
    cards = [c for c in (dg/"drm").glob("card*") if re.fullmatch(r"card\d+", c.name)]
    require(len(cards)==1 and not list(cards[0].glob(cards[0].name+"-*")),
            "NVIDIA is not headless")
    print("Nouveau",cards[0].name,"no connectors. Framebuffer",read("/proc/fb"))
    version = read(MODULE / "srcversion")
    print("GMUX module", version)
    require(version == VERSION and read(MODULE / "parameters/panel_ready") == "Y",
            "Unexpected GMUX build or unconfirmed panel route")
    require((GMUX / "driver").resolve(strict=True).name == "apple-gmux" and
            (IGPU / "driver").resolve(strict=True).name == "i915", "Unexpected display drivers")
    links = [p for p in IGPU.glob("supplier:*") if p.is_symlink()
             and (p / "supplier").resolve() == GMUX.resolve(strict=True)
             and (p / "consumer").resolve() == IGPU.resolve(strict=True)]
    require(len(links) == 1, "No unique GMUX supplier link to the Intel GPU")
    print("GMUX supplier link", links[0], "->", links[0].resolve(strict=True))
    card = read("/run/mbp113-intel.cards")
    require(re.fullmatch(r"/dev/dri/card[0-9]+", card), "Expected a single Intel DRM card")
    drm = Path("/sys/class/drm") / Path(card).name
    require(read(drm / "dev") == "226:" + drm.name.removeprefix("card") and
            (drm / "device").resolve(strict=True) == IGPU.resolve(strict=True),
            "Trial card is not on the Intel GPU")
    panels = list(drm.glob(drm.name + "-eDP-*"))
    require(len(panels) == 1, "Expected one Intel eDP connector")
    panel = panels[0]
    state = [read(panel / name) for name in ("status", "enabled", "dpms")]
    print("Intel", card, panel.name, *state)
    require(state == ["connected", "enabled", "On"] and
            "2880x1800" in read(panel / "modes").splitlines() and
            hashlib.sha256((panel / "edid").read_bytes()).hexdigest() == PANEL,
            "Expected active internal Retina panel")


def check_power():
    mode, test = read("/sys/power/mem_sleep"), read("/sys/power/pm_test")
    lid = read("/proc/acpi/button/lid/LID0/state")
    wake = read("/sys/devices/platform/PNP0C0D:00/power/wakeup")
    print("Sleep", mode, "PM test", test, "lid", lid, "lid wake", wake)
    require("[s2idle]" in mode.split() and "[none]" in test.split(), "Expected s2idle and no PM test")
    require(lid.split()[-1:] == ["open"], "Expected open lid")
    require(wake == "enabled" and re.search(r"^LID0\s+\S+\s+\*enabled\b", read("/proc/acpi/wakeup"), re.M),
            "Lid wake is not confirmed enabled")


def main():
    require(isinstance(PANEL, str) and re.fullmatch('[a-f0-9]{64}', PANEL),
            'A private panel fingerprint is required for verification')
    check_boot()
    check_graphics()
    check_power()
    stats = Path("/sys/power/suspend_stats")
    success, failure = (int(read(stats / key)) for key in ("success", "fail"))
    asleep = time.clock_gettime(time.CLOCK_BOOTTIME) - time.monotonic()
    print(f"Since boot, {success} successful suspends, {failure} failures, {asleep:.2f}s asleep")
    if success or failure or asleep > 0.5:
        print("Sleep activity already recorded. Review this boot before any further test.")
        return 3
    print("Fresh Intel managed GPU boot verified. No recorded suspend attempt.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"Verification stopped. {error}")
