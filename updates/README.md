# Reviewing Omarchy updates on a MacBookPro11,3

These files are for the managed Intel S3 setup tested with **`7.3.6-17-omarchy`**, a matching custom GMUX module and a separate NVIDIA boot option. The Intel boot image can outlive the modules it needs. Check that you can boot the fallback and have a recovery copy of the EFI files before changing kernels. Do not install this guard on an unrelated system.

## Preview

Run these commands from this directory. The tests use fake package lists and a temporary filesystem. They do not run pacman or access the network.

```sh
python3 -IB -m unittest discover -s . -p 'test_*.py'
```

For a live preview, run `./check-updates` as your regular desktop user. Add `--all` to include other package names. It needs Python 3.11+, Omarchy, pacman and `checkupdates` from `pacman-contrib`. It downloads repository metadata to a private temporary database, previews a full transaction and checks local boot and sleep files. It does not install packages.

Exit code **0** means no flagged changes, **1** means the check was incomplete and **2** means review is needed. An absent or disabled guard also triggers review. The preview cannot validate bootability, AUR builds or migrations that have yet to arrive. Its hook checksum matches the copy here, including the message text.

## Optional manual guard

The hook stops the **entire transaction** before package changes if it would upgrade or remove `linux-omarchy`. Pacman also treats a reinstall or downgrade as an upgrade. A first install, unrelated applications, headers alone and other kernels do not match. This applies across boot entries. It does not protect against every firmware, driver or bootloader change.

Review the two files first. Only proceed on the matching setup with an existing root-owned `/usr/local/lib/mbp113-managed` directory. If either destination exists, compare it with the source and preserve the existing version before deciding whether to replace it. Install the helper first.

```sh
sudo install -o root -g root -m 0755 kernel-guard /usr/local/lib/mbp113-managed/kernel-guard
sudo install -D -o root -g root -m 0644 00-mbp113-kernel-guard.hook /etc/pacman.d/hooks/00-mbp113-kernel-guard.hook
```

## When a transaction stops

Review the kernel change promptly. The guard can delay security updates. **Avoid partial upgrades.** Do not skip individual packages, add `IgnorePkg` or install selected updates after the repository databases have refreshed. Plan a full `omarchy update` with matching headers, graphics modules and a tested recovery path.

To allow the planned transaction, first check that the disabled filename is free, then rename only this hook. Pacman reads files ending in `.hook` on its next run.

```sh
hook=/etc/pacman.d/hooks/00-mbp113-kernel-guard.hook
sudo mv -n "$hook" "$hook.disabled"
```

After the full upgrade, verify the boot menu, matching kernel modules, DKMS builds and updated Intel boot image before choosing Intel S3. Review the kernel version required by the Intel startup checks and the preview. To re-enable the guard, use `sudo mv -n "$hook.disabled" "$hook"` in the same shell. To undo the manual setup entirely, move the disabled file and helper to a backup directory and restore any previous versions. Leave the rest of the managed Intel files in place.
