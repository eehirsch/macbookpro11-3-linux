#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Offline build only. No module load, module installation or system writes.
set -euo pipefail
fail() { printf '%s\n' "$*" >&2; exit 1; }
[[ $# == 1 ]] || fail 'Usage: bash driver/build.sh /path/to/linux-7.3.6/drivers/platform/x86/apple-gmux.c'
(( EUID != 0 )) || fail 'Run as an ordinary user.'
release=7.3.6-17-omarchy
headers=/usr/lib/modules/$release/build
[[ $(uname -r) == "$release" && -f $headers/Module.symvers ]] ||
    fail "This reference build requires $release and its matching prepared headers."
src=$(realpath -e -- "$1")
here=$(cd -- "$(dirname -- "$0")" && pwd -P)
umask 077
out=$(mktemp -d /tmp/mbp113-build.XXXXXXXX)
printf 'Private build directory: %s\n' "$out"
cp -- "$src" "$out/mbp113_gmux.c"
cp -- "$here"/{Makefile,direct.h} "$out/"
cd -- "$out"
sha256sum --check <<'HASHES'
b879350bb651082ba7dca3972af30a3e7f1d9bd43fb8c82253563989f2de670a  mbp113_gmux.c
f6cca790697cf1710e92a6de320ae9994583cd1722fee95a73c5c9210b36cb90  direct.h
HASHES
patch -p1 --fuzz=0 --batch --forward < "$here/mbp113-gmux.patch"
echo '38990742f8d71e3a029288e10bee24bd3740ea6fc30d95ca370304d979721bac  mbp113_gmux.c' | sha256sum --check
make -C "$headers" M="$out" W=1 modules
module=./mbp113_gmux.ko
[[ $(modinfo -F name "$module") == mbp113_gmux ]] || fail 'Wrong module name.'
[[ $(modinfo -F vermagic "$module") == "$release "* ]] || fail 'Kernel mismatch.'
[[ $(modinfo -F srcversion "$module") == B9E0CE5AEB8EC65A9B8A3CA ]] || fail 'Unrecognized source version.'
[[ -z $(modinfo -F alias "$module") ]] || fail 'Unexpected autoload alias.'
printf 'Build verified. No module was installed or loaded.\n'
