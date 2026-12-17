"""One pre-login visibility check. The caller owns the trial and its watchdog."""

from contextlib import ExitStack
import fcntl
import os
from pathlib import Path
import re
import secrets
import select
import stat
import struct
import termios
import time


_INTEL = Path("/sys/bus/pci/devices/0000:00:02.0")
_GRAPHICS = Path("/sys/class/graphics")
_TTY = Path("/dev/tty1")
_FBIOGET_CON2FBMAP = 0x460F
_FBIOPUT_CON2FBMAP = 0x4610
_KDGETMODE = 0x4B3B
_KDGKBMODE = 0x4B44
_CLEAR = b"\x1b[0m\x1b[2J\x1b[H"


def _require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def _check_node(info, major, minor):
    _require(stat.S_ISCHR(info.st_mode) and info.st_rdev == os.makedev(major, minor),
             "unexpected device node")


def _intel_fb(card):
    _require(re.fullmatch(r"/dev/dri/card[0-9]+", str(card)), "invalid DRM card")
    drm = Path("/sys/class/drm") / card.name
    pci = _INTEL.resolve(strict=True)
    _require((drm / "device").resolve(strict=True) == pci and
             (_INTEL / "driver").resolve(strict=True).name == "i915" and
             (_INTEL / "vendor").read_text().strip() == "0x8086" and
             (_INTEL / "device").read_text().strip() == "0x0d26",
             "expected this Mac's Intel i915 device")
    _check_node(card.lstat(), 226, int(card.name[4:]))
    matches = []
    for fb in _GRAPHICS.glob("fb[0-9]*"):
        if not re.fullmatch(r"fb[0-9]+", fb.name):
            continue
        if (fb / "device").resolve() not in (pci, drm.resolve(strict=True)):
            continue
        n = int(fb.name[2:])
        _require((fb / "dev").read_text().strip() == f"29:{n}", "unexpected fb dev_t")
        matches.append(n)
    _require(len(matches) == 1, "no unique framebuffer on Intel PCI device")
    return matches[0]


def _active_text(tty):
    def mode(request):
        return struct.unpack("=I", fcntl.ioctl(tty, request, bytes(4)))[0]

    _require(Path("/sys/class/tty/tty0/active").read_text().strip() == "tty1" and
             mode(_KDGETMODE) == 0 and mode(_KDGKBMODE) in (1, 3),
             "tty1 is not the active text console")
    _require(not any(Path("/run/systemd/sessions").glob("*")), "session already started")


def _mapping(fb):
    result = fcntl.ioctl(fb, _FBIOGET_CON2FBMAP, struct.pack("=II", 1, 0))
    console, number = struct.unpack("=II", result)
    _require(console == 1, "wrong virtual console")
    return number


def _challenge(tty):
    # No echo or input logging. Compare one character at a time and retain
    # only a match count, even if someone accidentally types a passphrase.
    code = str(10 + secrets.randbelow(90)).encode("ascii")
    cols, rows = os.get_terminal_size(tty)
    lines = (b"Intel managed GPU test", b"Type " + code + b" then press Enter within 55 seconds.",
             b"Do not enter a password.")
    prompt = _CLEAR
    for i, line in enumerate(lines):
        row = max(1, rows // 2 - 2) + 2 * i
        col = max(1, (cols - len(line)) // 2 + 1)
        prompt += f"\x1b[{row};{col}H\x1b[1;37;44m".encode() + line + b"\x1b[0m"
    termios.tcflush(tty, termios.TCIFLUSH)
    _require(os.write(tty, prompt) == len(prompt), "short console write")
    deadline = time.monotonic() + 55
    matched = 0
    while True:
        _active_text(tty)
        left = deadline - time.monotonic()
        if left <= 0:
            return False
        if not select.select([tty], [], [], min(left, 1.0))[0]:
            continue
        char = os.read(tty, 1)
        if not char or time.monotonic() >= deadline:
            return False
        if char in (b"\r", b"\n"):
            if matched == len(code):
                return True
            matched = 0
        elif matched < len(code) and char == code[matched:matched + 1]:
            matched += 1
        else:
            matched = len(code) + 1  # reject this whole line


def confirm(card: Path, after_map) -> bool:
    """Map only active tty1 to Intel and require a sighted response before login."""
    try:
        _require(os.geteuid() == 0, "pre-login privileges required")
        index = _intel_fb(card)
        flags = os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NOCTTY
        with ExitStack() as stack:
            tty = os.open(_TTY, flags | os.O_RDWR | os.O_NONBLOCK)
            stack.callback(os.close, tty)
            _check_node(os.fstat(tty), 4, 1)
            _active_text(tty)
            fb = os.open(f"/dev/fb{index}", flags | os.O_RDWR)
            stack.callback(os.close, fb)
            _check_node(os.fstat(fb), 29, index)
            old = _mapping(fb)
            if old != index:
                _require((_GRAPHICS / f"fb{old}").is_dir(), "no existing fbcon mapping")
                _active_text(tty)
                fcntl.ioctl(fb, _FBIOPUT_CON2FBMAP, struct.pack("=II", 1, index))
            _require(_mapping(fb) == index, "tty1 mapping failed")
            _active_text(tty)
            # Leave the firmware console intact through disk unlock. Only
            # let Nouveau replace it once the active VT is on Intel.
            after_map(card)
            _active_text(tty)
            _require(_mapping(fb) == index and _intel_fb(card) == index,
                     "lost the Intel console during Nouveau probe")
            saved = termios.tcgetattr(tty)
            settings = termios.tcgetattr(tty)
            settings[3] &= ~(termios.ECHO | termios.ECHONL | termios.ICANON |
                             termios.ISIG | termios.IEXTEN)
            settings[6][termios.VMIN] = 1
            settings[6][termios.VTIME] = 0
            try:
                termios.tcsetattr(tty, termios.TCSANOW, settings)
                accepted = _challenge(tty)
                _active_text(tty)
                return accepted and _mapping(fb) == index and _intel_fb(card) == index
            finally:
                try:
                    termios.tcflush(tty, termios.TCIFLUSH)
                    _require(os.write(tty, _CLEAR) == len(_CLEAR), "console clear failed")
                finally:
                    termios.tcsetattr(tty, termios.TCSANOW, saved)
    except (OSError, RuntimeError, ValueError, termios.error) as exc:
        print("Intel display confirmation failed:", exc, flush=True)
        return False
