# Apple GMUX patch for the Intel panel

This directory contains the changes to the Linux Apple GMUX driver. The [patch](mbp113-gmux.patch) and [additional header](direct.h) together reproduce the C sources used for the test module. The system's stock driver stays in place. The module name is `mbp113_gmux`, the PnP autoload alias is omitted and the trial requires explicit opt-in.

## Build without installing

Use an unprivileged account on the exact running release `7.3.6-17-omarchy` with matching prepared kernel headers, the kernel build toolchain, GNU patch, coreutils and kmod. The build refuses root and other kernel releases. Inspect the script and patch first. From the repository root, get the [unmodified v7.3.6 driver](https://github.com/gregkh/linux/blob/v7.3.6/drivers/platform/x86/apple-gmux.c) from a local kernel tree or download it separately.

```sh
src=$(mktemp -d) &&
  curl -fsSL https://raw.githubusercontent.com/gregkh/linux/v7.3.6/drivers/platform/x86/apple-gmux.c -o "$src/apple-gmux.c" &&
  bash driver/build.sh "$src/apple-gmux.c"
```

The build copies the input to a fresh private temporary directory, verifies SHA-256 before and after applying the patch, and checks the module name, kernel release, source version and lack of autoload aliases. It leaves the directory available for inspection. The script does not install or insert the module. There is no DKMS registration. A matching source version is a consistency check, not a security signature.

| Input or output | Expected value |
| --- | --- |
| Original driver SHA-256 | `b879350bb651082ba7dca3972af30a3e7f1d9bd43fb8c82253563989f2de670a` |
| Patched C file SHA-256 | `38990742f8d71e3a029288e10bee24bd3740ea6fc30d95ca370304d979721bac` |
| Module srcversion | `B9E0CE5AEB8EC65A9B8A3CA` |

## Review before any hardware work

The patch is specific to the board and PCI device types checked in the source. It requires an indexed GMUX, version 4.0.8, the expected starting panel selectors and an available backlight. With Intel still unbound, it checks that Haswell ports A and E are disabled, verifies port A detection, requests four lanes when needed and checks readback. It routes the internal panel and display data channel to Intel. Firmware external routing is left alone during the handoff.

The new stateless device link makes the Intel GPU a consumer of GMUX. That orders GMUX resume before i915 and reverses the order on suspend. This link alone did not establish reliable S3. See [the rest of the boot sequence](../docs/setup.md).

**Never switch these drivers in a running graphical session.** The driver writes hardware registers. A failed handoff can leave the panel blank even if a later check stops startup. A successful build alone says nothing about safe operation on a machine.

## Sources and prior work

The original driver is credited to Canonical, Andreas Heider, Lukas Wunner and Orlando Chamberlain in the upstream source. The December 2026 changes add an opt-in board check, display handoff and power-management ordering. The patch preserves the upstream attribution. The driver and its modifications use [GPL-2.0-only](COPYING).

- [Linux v7.3.6 Apple GMUX source](https://github.com/gregkh/linux/blob/v7.3.6/drivers/platform/x86/apple-gmux.c)
- [Related i915 discussion of a Haswell Retina four-lane quirk](https://lists.openwall.net/linux-kernel/2026/10/30/847)
- [Earlier Intel display work on the different MacBookPro11,5](https://github.com/bbatchelder/macbookpro11-5-intel-efi)
- [Related Linux work on the MacBookPro11,3](https://github.com/arcesannemannmartin/macbookpro11-3-linux-fixes)
