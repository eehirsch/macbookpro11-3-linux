# MacBookPro11,3 on Linux

**Intel Retina graphics, deep sleep and faster wake on a dual-GPU 15-inch MacBook Pro**

On one MacBookPro11,3 running Omarchy, the internal display worked at 2880 × 1800 on Intel graphics. The laptop woke from S3 on lid open. Moving secondary CPU startup out of the early resume path cut the measured kernel interval from **18.255 to 2.544 seconds** on AC. The battery trial measured **2.560 seconds**. These numbers measure one part of wake, not the time until a usable desktop.

> [!WARNING]
> **Experimental.** Earlier attempts at deep sleep hung and required forced resets. This project contains a kernel patch that writes display registers, a boot path that can request a restart, and suspend hooks that temporarily take CPUs offline. Keep a known-good boot option and recovery media. The public examples deliberately require local configuration.

## Start with your own wake times

Already using Linux and wondering why resume takes so long? This command reads the current boot's kernel journal. It needs Python 3 and permission to read the journal. It does not load drivers, change settings or put the machine to sleep.

```sh
python3 -IB tools/resume_times.py
```

If the last boot is more useful, add `-1`. On the test machine, bringing secondary CPUs back online accounted for **15.970 seconds** of the slow Intel resume. The NVIDIA boot had a similar delay. [See the timing method, battery readings and limitations](docs/results.md).

## What changed

1. **Internal display.** A modified Apple GMUX driver checks the Haswell display lanes and routes the built-in panel to Intel before i915 starts. A Linux device link orders GMUX and i915 during suspend and resume.
2. **NVIDIA power management.** After the Intel console appears, Nouveau binds to the GT 750M without taking over the display. This lets the NVIDIA driver participate in system suspend. The experiment does not implement dynamic GPU switching.
3. **Fast wake.** A helper offlines logical CPUs 7 through 1 before S3. After resume it restores the normal sleep preference and brings all eight CPUs back. The integrated hooks include cleanup on failure.

| What you want to do | Where to start |
| --- | --- |
| Compare timings and battery readings | [Measurements and test procedure](docs/results.md) |
| Review or compile the driver without loading it | [GMUX patch and build](driver/README.md) |
| Understand the experimental installation or recover from a failed test | [Staging, boot and recovery](docs/setup.md) |
| Inspect the panel checks, systemd units and suspend cleanup | [Managed boot sources](managed/README.md) |
| Protect a version-specific Omarchy setup | [Optional package guard and update preview](updates/README.md) |

## Compatibility and test status

The test machine has a Core i7-4960HQ, Intel Iris Pro P5200, GeForce GT 750M and an internal Retina panel. The tested software was Omarchy 4.6.1-1 with Hyprland, UWSM, Limine and kernel `7.3.6-17-omarchy`. Check the exact model identifier with `cat /sys/class/dmi/id/product_name`. The case number A1398 alone is insufficient.

The two fast wake measurements came from supervised, single-cycle helpers. The persistent hooks passed preflight on the development machine. Repeated physical cycles through those hooks, cold startup on battery, external displays, other kernels and other machines still need independent testing. The public examples omit the original panel fingerprint and boot images. No installer is included.

## Contributing

Run `bash test.sh` on Linux with Python 3.11 or later to exercise the offline tests. No root access, Mac hardware or network is required. The driver build is a separate check.

Reports from owners of the same model are especially useful. Include the model, kernel release, active GPU, sleep mode, power source, the timing tool's summary and whether display, lock, CPU count and Wi-Fi recovered. State which changes you tried. **Keep full journals, serial numbers, disk identifiers, panel data and boot images private.** A report from an existing boot is useful without risking another suspend.

I tested this setup on my own MacBookPro11,3. This is an independent experiment and has not been reviewed or accepted upstream.
