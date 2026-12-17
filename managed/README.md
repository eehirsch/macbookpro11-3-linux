# Managed Intel boot and fast S3 wake

These reference sources describe an experimental internal-display setup for a
MacBookPro11,3 on Linux 7.3.6-17-omarchy. Boot and suspend failures can leave
the machine unresponsive. Keep a separate working graphics entry as the
default, have a recovery plan, and save work before hardware testing. The
fallback timer cannot recover a kernel hang or a failure before disk unlock.

## Run the offline tests

From the repository root, on Linux with Python 3.11 or newer and a POSIX shell,
run the following as a regular user.

```sh
python3 -IB -m unittest discover -s managed/tests -v
```

The tests use fake hardware files, simulated console input and a temporary
generator output directory. They exercise startup and lid checks, partial CPU
changes, recovery retries and repeated cycles. They do not load drivers,
change system settings, start system services or test physical wake.

## What the reference expects

| Source | Location in the experimental system |
| --- | --- |
| `trial.py`, `confirm.py`, `observe.py`, `suspend.py` | Root-controlled `/usr/local/lib/mbp113-managed/` |
| Separate custom GMUX module for this kernel | `/usr/local/lib/mbp113-managed/mbp113_gmux.ko` |
| `units/*.example` | Examples of units under `/etc/systemd/system/` with the final `.example` removed |
| `mbp113-fast-wake` | Source for the executable systemd generator at `/etc/systemd/system-generators/mbp113-fast-wake` |
| `verify.py` | Optional read-only post-login check, run separately on the tested system |

The public sources omit the local panel identifier. Both `trial.PANEL_SHA`
and `verify.PANEL` default to `None` and stop their respective entry points.
A private adaptation requires the same independently verified lowercase SHA-256
digest of the internal panel's raw EDID in both places. Keep that value private.
The model, board, PCI device types, kernel, driver build and display wiring
checks remain specific to the tested configuration. Revalidate them for any
new build. The reduced `observe.py` supplies only the confirmation lock.

## How the pieces fit

1. A separate, opt-in boot entry must defer both graphics drivers, exclude
   stock Apple GMUX and select the managed target. The exact required options
   are in `trial.verify_args`. The examples assume systemd, the internal
   panel, an open lid, an available text console on tty1, and compatible
   i915, Nouveau and custom GMUX drivers. External displays are untested.
2. After disk unlock, the trial routes the panel before starting i915, maps
   tty1 to Intel, then loads Nouveau without display connectors. Enter only
   the two visible digits at the test prompt within 55 seconds. If the prompt
   is missing, type nothing. The example watchdog requests a clean reboot
   after 90 seconds on an unconfirmed boot without a login session.
3. The desktop must use the validated Intel card recorded in
   `/run/mbp113-intel.cards`. The boot begins in light sleep mode. The
   generator adds hooks only to ordinary systemd suspend for the managed
   entry. When a separate suspend request arrives, the hook checks the
   machine, takes logical CPUs 7 through 1 offline and selects S3. It restores
   light sleep and all eight CPUs on return, with another cleanup attempt
   if the service fails. A preparation failure can fall back to light sleep
   after safe cleanup. A failed restoration retains a marker for recovery.

The examples do not include boot images, a loader menu, personal desktop
settings, a prebuilt kernel module or an installer. A local hardware check
must confirm actual S3 entry and return, CPU restoration, display, lock and
network recovery. Passing the offline suite alone cannot establish those results.
