# Experimental installation and recovery

Read this before considering any machine changes. These are engineering notes for adapting one known configuration. The [timing tool](results.md#check-existing-records-first) is useful on its own. It is safe to stop there.

> [!CAUTION]
> This experiment changes which GPU owns the internal panel. It can produce a black screen, trigger a watchdog reboot, hang in suspend or leave the system unable to start. Never test with unsaved work, a single unverified boot path, a closed lid, a dock or an external display. Never insert the driver from a running desktop.

## 1. Check the starting point

Use an existing boot. Record the results privately. These commands read local state.

```sh
cat /sys/class/dmi/id/product_name /sys/class/dmi/id/board_name
uname -r
lspci -nnk | grep -A3 -Ei 'VGA|3D controller|Display controller'
cat /sys/devices/system/cpu/online /sys/power/mem_sleep /sys/power/pm_test
ls -1 /usr/lib/modules
findmnt /boot
```

The reference machine reported MacBookPro11,3, board family `Mac-2BD1B31983FE1663`, Intel `8086:0d26` at 00:02.0 and NVIDIA `10de:0fe9` at 01:00.0. Both PCI devices were visible. The firmware display was on NVIDIA. The driver additionally checks subsystem IDs and an indexed GMUX 4.0.8. Deep sleep requires eight online logical CPUs, available s2idle and deep modes, enabled lid wake and no active kernel PM test. Stop on a mismatch. Do not remove checks to make an incompatible machine pass.

The driver is built for one release. Review [the build procedure](../driver/README.md) and run the offline tests in the project root first. The examples assume systemd, kmod, a readable tty1 after unlock, the Omarchy graphical login path and UWSM. A system whose initramfs has already bound i915 or Nouveau will fail the handoff.

## 2. Plan a way back before deploying

- Keep a tested NVIDIA boot as the default. The development machine used `module_blacklist=i915 plymouth.enable=0` for that entry. Leave a working default unchanged. Check that selecting a trial once cannot make it the remembered default.
- Keep a separate rescue boot or live USB and confirm you can unlock and mount the installed system. Save the EFI partition, working menu, existing configuration, installed package versions and full matching module tree to private storage. Verify the copy. A root filesystem snapshot may exclude the EFI partition and home directory.
- Record every added or replaced path and its original permissions. Preserve prior versions. Keep your normal kernel, existing recovery entries and stock Apple module. Rehearse the recovery steps below before trying a new entry.

## 3. Prepare local copies

The public code stops before the hardware trial unless you supply a private panel fingerprint. Work in a separate, untracked staging directory. Use a known-good display boot to identify the connected, enabled built-in eDP connector under `/sys/class/drm/`. Verify it belongs to the intended internal panel, offers 2880 × 1800 and has a nonempty, valid EDID. Hash its raw `edid` file with `sha256sum`. Never use the hash of an empty file. Place the same lowercase digest as a quoted Python string in the local copies of `trial.PANEL_SHA` and `verify.PANEL`. If the fingerprint changes between routes, investigate before proceeding.

The following layout documents how the pieces were installed. Only use reviewed, root-controlled files for system services. Never make a privileged unit execute a helper from a writable checkout.

| Source | Local destination and role |
| --- | --- |
| [Managed helpers](../managed/README.md) and locally built `mbp113_gmux.ko` | `/usr/local/lib/mbp113-managed/`, root-owned directory mode 0700. Keep the module and the four Python helpers `trial.py`, `confirm.py`, `observe.py`, `suspend.py` root-owned and readable only by root. Keep a private user-readable copy of `verify.py` elsewhere. |
| [Four example units](../managed/units) | `/etc/systemd/system/`, root-owned mode 0644, removing only the final `.example` suffix. The target pulls in the service and return timer. Never enable them for normal boots. |
| [UWSM selection](../examples/90-mbp113-intel.example) | `~/.config/uwsm/env.d/90-mbp113-intel` for the desktop user. It uses the validated card path created in `/run` on this boot. Check for later overrides. |
| [Generator](../managed/mbp113-fast-wake) | Only after confirming the basic Intel boot, install the reviewed generator as `/etc/systemd/system-generators/mbp113-fast-wake`, root-owned **0755**. The source in this repository is inert until made executable. |
| [Lid policy example](../examples/90-mbp113-lid.conf.example) | Optional `/etc/systemd/logind.conf.d/90-mbp113-lid.conf`. This policy applies **globally**, including NVIDIA boots, AC power and docked sessions. Skip it if that behavior is unwanted. |

Check the units with `systemd-analyze verify` using their deployed names. Reload systemd after changing unit files or the generator. Verify that the normal boot does not acquire the fast wake drop-in. Do not start the target, watchdog or boot service interactively.

## 4. Isolate the Intel boot

The reference Limine setup used a separate copy of the matching unified kernel image (UKI) and a distinct menu entry. Keep your own root, encryption and filesystem arguments. The following are the **graphics and trial arguments only** for the Intel entry. Replace conflicting options on the new entry alone.

```text
modprobe.blacklist=i915,nouveau plymouth.enable=0 module_blacklist=apple_gmux mbp113.direct=1 mbp113.managed=1 systemd.unit=mbp113-managed.target
```

Check the effective command line, any embedded arguments and driver loading in your own boot chain. Keep signature verification and any Limine path digest valid. The reference setup used the image's BLAKE2b digest after the path's `#`. Never copy another machine's boot menu, volume identifiers or keys. Verify that the normal entry is still the default.

1. Start the trial manually with power connected for the first test. The code also permits a battery start. Unlock the disk at the normal readable prompt. At **Intel managed GPU test**, type only the two digits displayed and press Enter within 55 seconds. This is a visibility check. Never type a password into it.
2. If the code is invisible, enter nothing. After local filesystems mount, the 90-second timer can request a clean reboot if the panel remains unconfirmed and no login session exists. A failed disk unlock or kernel hang can prevent it. Select the normal entry on return.
3. After a successful login, keep the lid open. Run `python3 -IB verify.py` from your private copy. Exit 0 indicates a verified fresh boot. Exit 3 means prior sleep activity was recorded. Check display routing, 2880 × 1800 output, actual Intel rendering, lock, Wi-Fi, and all CPUs before considering sleep. Prefer a separate boot for enabling and validating the generator.
4. Verify `systemctl cat systemd-suspend.service` shows the expected managed-only drop-in, including both restore paths. Run the installed preflight below. It should leave `[s2idle] deep` selected with CPUs `0-7` online.

```sh
sudo /usr/bin/python3 -IBu /usr/local/lib/mbp113-managed/suspend.py check
```

Never run `prepare` by hand. It changes CPU availability. If all checks pass, follow the [supervised test protocol](results.md#evaluate-a-configured-machine). A successful simulated suspend cannot establish that firmware will return from S3.

## Recovery and removal

- **Failed boot or blank panel.** Return to the normal default. Inspect `journalctl --list-boots` and use the failed boot's offset in `journalctl -b -1 -u mbp113-managed.service -u mbp113-managed-return.service -u systemd-suspend.service`. Do not repeat an unchanged failing trial. Use rescue media if the normal entry also fails.
- **Unexpected state after wake.** Keep the lid open. Check the online CPUs and selected sleep mode. If `/run/mbp113-fast-wake.restore` remains, confirm the system is fully awake, no sleep is queued and `systemd-suspend.service` is inactive. Only in that state, use `sudo /usr/bin/python3 -IBu /usr/local/lib/mbp113-managed/suspend.py restore` and check again. Do not delete the marker manually.
- **Remove the experiment.** From the working fallback boot, remove just the trial entry, preserve other menu changes and move the generator and four trial units out of their active directories. Restore any previous UWSM and lid settings. Reload systemd and verify the drop-in is absent. Undo the [package guard](../updates/README.md) before removing its helper directory. Retire only the trial files and image after checking that nothing else uses them. Do not unload active GPU modules.
- **After a kernel change.** An old EFI image can survive after its modules disappear. Verify the matching module tree, headers and other drivers. Rebuild and review the custom module, kernel and source-version checks together. Keep using the known-good fallback until the new combination is verified.
