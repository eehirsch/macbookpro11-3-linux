#!/usr/bin/env bash
# Only offline tests. No driver loading, power events or package transactions.
set -euo pipefail
cd -- "$(dirname -- "$0")"
bash -n driver/build.sh
sh -n updates/kernel-guard
sh -n managed/mbp113-fast-wake
sh -n examples/90-mbp113-intel.example
for suite in managed/tests tools updates; do
    echo "Running $suite"
    python3 -IB -m unittest discover -s "$suite" -p 'test_*.py'
done
